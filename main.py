from pathlib import Path
import os



import httpx

from fastapi import FastAPI, HTTPException, Query

from fastapi.responses import FileResponse, JSONResponse

from fastapi.staticfiles import StaticFiles



from cache import DEFAULT_TTL_SEC, WeekCache

from fetch_log import setup_fetch_logging

from filters import _parse_csv_param, filter_listing_items, unique_golf_courses

from geocode import geocode_golf_course

from golfmon.fetcher import DEFAULT_DAYS as GOLFMON_DEFAULT_DAYS, GolfmonClient

from golfpang.fetcher import GolfpangClient, SORT_KEYS as GOLFPANG_SORT_KEYS

from merge import merge_responses, paginate_items, sort_items

from teeupnjoy.fetcher import DEFAULT_DAYS, TeeupnjoyClient



def _load_dotenv() -> None:
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

setup_fetch_logging()

app = FastAPI(title="Golf Join Viewer")

golfpang_client = GolfpangClient()

teeupnjoy_client = TeeupnjoyClient()

golfmon_client = GolfmonClient()

week_cache = WeekCache()



STATIC_DIR = Path(__file__).resolve().parent / "static"

PAGE_SIZE = 100





def _normalize_sort(sort: str) -> str:

    if sort in GOLFPANG_SORT_KEYS or sort in {"join_type", "source", "course"}:

        return sort

    return "date"





def _golfpang_needs_live(
    *,
    ampm: str,
    sector: str,
    cust_nick: str,
) -> bool:
    return bool(ampm or cust_nick.strip())


def _apply_listing_filters(
    items: list[dict],
    *,
    rd_date: str,
    time_from: str,
    time_to: str,
    regions: list[str],
    jitype: str,
    clubname: str,
    cady_chk: str,
) -> list[dict]:
    return filter_listing_items(
        items,
        rd_date=rd_date,
        time_from=time_from,
        time_to=time_to,
        regions=regions,
        jitype=jitype,
        clubname=clubname,
        cady_chk=cady_chk,
    )


def _apply_listing_filters_with_courses(
    items: list[dict],
    *,
    rd_date: str,
    time_from: str,
    time_to: str,
    regions: list[str],
    jitype: str,
    clubname: str,
    cady_chk: str,
) -> tuple[list[dict], list[str]]:
    base_items = filter_listing_items(
        items,
        rd_date=rd_date,
        time_from=time_from,
        time_to=time_to,
        regions=regions,
        jitype=jitype,
        clubname="",
        cady_chk=cady_chk,
    )
    courses = unique_golf_courses(base_items)
    if clubname.strip():
        filtered = filter_listing_items(base_items, clubname=clubname)
    else:
        filtered = base_items
    return filtered, courses





def _paginate_sorted(
    items: list[dict],
    *,
    sort: str,
    sort_dir: str,
    page: int,
    meta: dict,
    from_cache: bool,
) -> dict:
    sorted_items = sort_items(items, sort, descending=(sort_dir == "desc"))

    result = paginate_items(sorted_items, page, PAGE_SIZE)

    result.update(meta)

    result["from_cache"] = from_cache

    return result





def _get_golfmon_week(*, refresh: bool, allow_empty: bool = False) -> tuple[dict, bool, bool]:

    try:

        return week_cache.get_or_fetch(

            "golfmon",

            lambda: {**golfmon_client.fetch_week(days=GOLFMON_DEFAULT_DAYS), "source": "golfmon"},

            refresh=refresh,

        )

    except (ValueError, httpx.HTTPStatusError) as exc:

        if not allow_empty:

            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return {

            "items": [],

            "page": 1,

            "total_pages": 1,

            "total_count": 0,

            "fetched_count": 0,

            "date_from": None,

            "date_to": None,

            "source": "golfmon",

            "error": str(exc),

        }, False, False





def _get_teeupnjoy_week(*, refresh: bool, allow_empty: bool = False) -> tuple[dict, bool, bool]:

    try:

        return week_cache.get_or_fetch(

            "teeupnjoy",

            lambda: {**teeupnjoy_client.fetch_week(days=DEFAULT_DAYS), "source": "teeupnjoy"},

            refresh=refresh,

        )

    except (ValueError, httpx.HTTPStatusError) as exc:

        if not allow_empty:

            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return {

            "items": [],

            "page": 1,

            "total_pages": 1,

            "total_count": 0,

            "fetched_count": 0,

            "date_from": None,

            "date_to": None,

            "source": "teeupnjoy",

            "error": str(exc),

        }, False, False





def _get_golfpang_week(*, refresh: bool) -> tuple[dict, bool, bool]:

    return week_cache.get_or_fetch(

        "golfpang",

        lambda: {

            **golfpang_client.fetch_week(
                days=DEFAULT_DAYS,
                sort="green_fee",
            ),

            "source": "golfpang",

        },

        refresh=refresh,

    )





@app.get("/api/joins")

def get_joins(

    page: int = Query(1, ge=1),

    sort: str = Query("date"),

    sort_dir: str = Query("asc"),

    source: str = Query("all"),

    site: str = Query(""),

    refresh: bool = Query(False),

    rd_date: str = Query(""),

    time_from: str = Query(""),

    time_to: str = Query(""),

    ampm: str = Query(""),

    sector: str = Query(""),

    region: str = Query(""),

    clubname: str = Query(""),

    jitype: str = Query(""),

    cust_nick: str = Query(""),

    cady_chk: str = Query(""),

):

    sort = _normalize_sort(sort)

    sort_dir = sort_dir if sort_dir in {"asc", "desc"} else "asc"

    if site in {"all", "golfpang", "teeupnjoy", "golfmon"}:

        source = site

    source = source if source in {"all", "golfpang", "teeupnjoy", "golfmon"} else "all"

    region_list = _parse_csv_param(region)
    if not region_list and sector.strip():
        region_list = [sector.strip()]

    golfpang_sort = sort if sort in GOLFPANG_SORT_KEYS else "date"

    golfpang_live = _golfpang_needs_live(

        ampm=ampm,

        sector=sector,

        cust_nick=cust_nick,

    )



    try:

        if source == "golfpang":

            if golfpang_live:

                result = golfpang_client.fetch_joins(
                    page=page,
                    sort=golfpang_sort,
                    rd_date=rd_date,
                    ampm=ampm,
                    sector=sector,
                    clubname="",
                    jitype=jitype,
                    cust_nick=cust_nick,
                )
                items, golf_courses = _apply_listing_filters_with_courses(
                    result["items"],
                    rd_date=rd_date,
                    time_from=time_from,
                    time_to=time_to,
                    regions=region_list,
                    jitype=jitype,
                    clubname=clubname,
                    cady_chk=cady_chk,
                )
                result["items"] = sort_items(
                    items,
                    sort,
                    descending=(sort_dir == "desc"),
                )
                result["fetched_count"] = len(result["items"])
                result["total_count"] = len(result["items"])
                result["golf_courses"] = golf_courses
                result["from_cache"] = False
                result["refreshing"] = False

            else:

                golfpang_data, from_cache, refreshing = _get_golfpang_week(refresh=refresh)

                items, golf_courses = _apply_listing_filters_with_courses(
                    golfpang_data["items"],
                    rd_date=rd_date,
                    time_from=time_from,
                    time_to=time_to,
                    regions=region_list,
                    jitype=jitype,
                    clubname=clubname,
                    cady_chk=cady_chk,
                )

                result = _paginate_sorted(
                    items,
                    sort=sort,
                    sort_dir=sort_dir,
                    page=page,

                    meta={

                        "date_from": golfpang_data.get("date_from"),

                        "date_to": golfpang_data.get("date_to"),

                        "requested_source": "golfpang",

                        "golf_courses": golf_courses,

                    },

                    from_cache=from_cache,

                )
                result["refreshing"] = refreshing

            result["requested_source"] = "golfpang"

            return result



        if source == "teeupnjoy":

            teeupnjoy_data, from_cache, refreshing = _get_teeupnjoy_week(refresh=refresh)

            items, golf_courses = _apply_listing_filters_with_courses(
                teeupnjoy_data["items"],
                rd_date=rd_date,
                time_from=time_from,
                time_to=time_to,
                regions=region_list,
                jitype=jitype,
                clubname=clubname,
                cady_chk=cady_chk,
            )

            result = _paginate_sorted(
                items,
                sort=sort,
                sort_dir=sort_dir,
                page=page,

                meta={

                    "date_from": teeupnjoy_data.get("date_from"),

                    "date_to": teeupnjoy_data.get("date_to"),

                    "requested_source": "teeupnjoy",

                    "golf_courses": golf_courses,

                },

                from_cache=from_cache,

            )
            result["refreshing"] = refreshing
            return result



        if source == "golfmon":

            golfmon_data, from_cache, refreshing = _get_golfmon_week(refresh=refresh)

            items, golf_courses = _apply_listing_filters_with_courses(
                golfmon_data["items"],
                rd_date=rd_date,
                time_from=time_from,
                time_to=time_to,
                regions=region_list,
                jitype=jitype,
                clubname=clubname,
                cady_chk=cady_chk,
            )

            result = _paginate_sorted(
                items,
                sort=sort,
                sort_dir=sort_dir,
                page=page,

                meta={

                    "date_from": golfmon_data.get("date_from"),

                    "date_to": golfmon_data.get("date_to"),

                    "requested_source": "golfmon",

                    "golf_courses": golf_courses,

                },

                from_cache=from_cache,

            )
            result["refreshing"] = refreshing

            if golfmon_data.get("warnings"):

                result["warnings"] = golfmon_data["warnings"]

            return result



        teeupnjoy_data, tnj_cache, tnj_refreshing = _get_teeupnjoy_week(refresh=refresh, allow_empty=True)

        teeupnjoy_items, teeupnjoy_courses = _apply_listing_filters_with_courses(
            teeupnjoy_data["items"],
            rd_date=rd_date,
            time_from=time_from,
            time_to=time_to,
            regions=region_list,
            jitype=jitype,
            clubname=clubname,
            cady_chk=cady_chk,
        )

        teeupnjoy_payload = {

            **teeupnjoy_data,

            "items": teeupnjoy_items,

            "total_count": len(teeupnjoy_items),

            "source": "teeupnjoy",

        }



        golfmon_data, gm_cache, gm_refreshing = _get_golfmon_week(refresh=refresh, allow_empty=True)

        golfmon_items, golfmon_courses = _apply_listing_filters_with_courses(
            golfmon_data["items"],
            rd_date=rd_date,
            time_from=time_from,
            time_to=time_to,
            regions=region_list,
            jitype=jitype,
            clubname=clubname,
            cady_chk=cady_chk,
        )

        golfmon_payload = {

            **golfmon_data,

            "items": golfmon_items,

            "total_count": len(golfmon_items),

            "source": "golfmon",

        }



        if golfpang_live:

            golfpang_payload = golfpang_client.fetch_week(
                days=DEFAULT_DAYS,
                sort="green_fee",
                rd_date=rd_date,
                ampm=ampm,
                sector=sector,
                clubname="",
                jitype=jitype,
                cust_nick=cust_nick,
            )
            golfpang_items, golfpang_courses = _apply_listing_filters_with_courses(
                golfpang_payload["items"],
                rd_date=rd_date,
                time_from=time_from,
                time_to=time_to,
                regions=region_list,
                jitype=jitype,
                clubname=clubname,
                cady_chk=cady_chk,
            )
            golfpang_payload["items"] = golfpang_items
            golfpang_payload["total_count"] = len(golfpang_items)
            golfpang_payload["fetched_count"] = len(golfpang_items)
            gp_cache = False
            gp_refreshing = False

        else:

            golfpang_data, gp_cache, gp_refreshing = _get_golfpang_week(refresh=refresh)

            golfpang_items, golfpang_courses = _apply_listing_filters_with_courses(
                golfpang_data["items"],
                rd_date=rd_date,
                time_from=time_from,
                time_to=time_to,
                regions=region_list,
                jitype=jitype,
                clubname=clubname,
                cady_chk=cady_chk,
            )

            golfpang_payload = {

                **golfpang_data,

                "items": golfpang_items,

                "total_count": len(golfpang_items),

            }



        golfpang_payload["source"] = "golfpang"



        result = merge_responses(
            golfpang_payload,
            teeupnjoy_payload,
            golfmon_payload,
            sort=sort,
            sort_dir=sort_dir,
            page=page,

            page_size=PAGE_SIZE,

        )

        result["golf_courses"] = sorted(
            set(golfpang_courses) | set(teeupnjoy_courses) | set(golfmon_courses),
            key=lambda value: value.casefold(),
        )

        result["date_from"] = (
            teeupnjoy_data.get("date_from")
            or golfpang_payload.get("date_from")
            or golfmon_data.get("date_from")
        )

        result["date_to"] = (
            teeupnjoy_data.get("date_to")
            or golfpang_payload.get("date_to")
            or golfmon_data.get("date_to")
        )

        result["requested_source"] = "all"

        result["from_cache"] = tnj_cache and gm_cache and gp_cache

        result["refreshing"] = tnj_refreshing or gm_refreshing or gp_refreshing

        if teeupnjoy_data.get("error"):

            result["teeupnjoy_error"] = teeupnjoy_data["error"]

        if golfmon_data.get("error"):

            result["golfmon_error"] = golfmon_data["error"]

        return result

    except ValueError as exc:

        raise HTTPException(status_code=502, detail=str(exc)) from exc





@app.get("/")

def index():

    return FileResponse(

        STATIC_DIR / "index.html",

        headers={"Cache-Control": "no-store"},

    )





@app.get("/favicon.ico")

def favicon():

    return FileResponse(

        STATIC_DIR / "favicon.svg",

        media_type="image/svg+xml",

        headers={"Cache-Control": "public, max-age=86400"},

    )





@app.get("/api/geocode")

def geocode(

    golf_course: str = Query(..., min_length=1),

    region: str = Query(""),

):

    return JSONResponse(

        geocode_golf_course(golf_course, region),

        headers={"Cache-Control": "public, max-age=86400"},

    )





@app.get("/api/health")

def health():

    return JSONResponse(

        {

            "status": "ok",

            "supports_source_filter": True,

            "supports_cache": True,

            "supports_background_refresh": True,

            "cache_ttl_sec": DEFAULT_TTL_SEC,

            "sources": ["all", "golfpang", "teeupnjoy", "golfmon"],

        },

        headers={"Cache-Control": "no-store"},

    )





app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")





@app.on_event("shutdown")

def shutdown() -> None:

    golfpang_client.close()

    teeupnjoy_client.close()

    golfmon_client.close()

    week_cache.clear()



#!/usr/bin/env python3
"""Scan golfmon.net Vite JS bundles for API paths."""

from __future__ import annotations

import re
import sys
from pathlib import Path

URL_RE = re.compile(r'url:\s*[`"\']([^`"\']+)[`"\']')


def scan_file(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    return {match.group(1) for match in URL_RE.finditer(text)}


def main() -> None:
    root = Path(__file__).resolve().parent
    urls: set[str] = set()
    for path in sorted(root.glob("*.js")):
        urls.update(scan_file(path))

    for url in sorted(urls):
        if url.startswith("/"):
            print(url)


if __name__ == "__main__":
    main()

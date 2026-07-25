from __future__ import annotations

import logging
import sys

_ROOT = logging.getLogger("golf.fetch")


def setup_fetch_logging(level: int = logging.INFO) -> None:
    if _ROOT.handlers:
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(name)s] %(message)s", datefmt="%H:%M:%S")
    )
    _ROOT.addHandler(handler)
    _ROOT.setLevel(level)
    _ROOT.propagate = False


def get_logger(source: str) -> logging.Logger:
    return _ROOT.getChild(source)

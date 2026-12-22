"""Geriye uyumluluk: `python -m umrebul.crawl` → `umrebul crawl`.

    python -m umrebul.crawl [--source ID] [--workers 6] [--no-cache]
    python -m umrebul.crawl --registry
    python -m umrebul.crawl --add https://acente.com
"""
from __future__ import annotations

import sys

from .cli import main as cli_main


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--registry" in argv:
        return cli_main(["registry"])
    if "--add" in argv:
        i = argv.index("--add")
        return cli_main(["add", argv[i + 1]])
    verbose = [a for a in argv if a in ("-v", "--verbose")]
    rest = [a for a in argv if a not in ("-v", "--verbose")]
    return cli_main(verbose + ["crawl", *rest])


if __name__ == "__main__":
    raise SystemExit(main())

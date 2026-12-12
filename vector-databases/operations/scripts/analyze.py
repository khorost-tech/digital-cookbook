"""Разбор осей стенда vector-databases/operations.

    python3 scripts/analyze.py rebuild   → код 0 — без ошибок
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.common import read  # noqa: E402


def main():
    axis = sys.argv[1]
    by = read(axis)
    for v, r in by.items():
        if r["outcome"] == "error":
            raise SystemExit("%s: %s" % (v, r["detail"]))
    if axis == "monitor" and not by["canary"]["quiet_without_regressions"]:
        raise SystemExit("контроль: монитор тревожит без регрессий")
    for v, r in by.items():
        print("%-16s %-9s %s" % (v, r["outcome"], r["detail"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Разбор осей стенда vector-databases/filtering.

    python3 scripts/analyze.py topics   → код 0 — без ошибок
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
    if axis == "topics" and not by["sizes"]["in_range"]:
        raise SystemExit("контроль: темы вышли за 2–25% корпуса")
    for v, r in by.items():
        print("%-16s %-9s %s" % (v, r["outcome"], r["detail"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Разбор осей стенда vector-databases/hybrid: контроль первым.

    python3 scripts/analyze.py control   → разбор оси, код 0 — контроль сошёлся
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
    if axis == "control" and not (by["metrics"]["agree"] and by["rrf"]["identical"]):
        raise SystemExit("контроль: метрики или RRF разошлись")
    for v, r in by.items():
        print("%-10s %-9s %s" % (v, r["outcome"], r["detail"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

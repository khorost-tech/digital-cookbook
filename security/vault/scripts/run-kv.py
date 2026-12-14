"""Ось kv: версии, check-and-set, мягкое удаление и уничтожение, max_versions в KV v2.

    python3 scripts/run-kv.py
"""

from common import outcome, run
from stack import bench

KEYS = ("version1_read", "cas_rejected", "deleted_read_empty", "undelete_restores", "destroyed_unreadable", "oldest_pruned")


def measure(v):
    r = bench("kv")
    ok = all(r[k] for k in KEYS) and r["versions_kept"] == [2, 3, 4]
    return {"probe": "kv/exp/db: max_versions 3, записи v1–v3, cas=2, delete/undelete, destroy v2, запись v4", **r,
            "outcome": outcome(ok),
            "detail": "; ".join("%s: %s" % (k, r[k]) for k in KEYS) + "; хранятся версии %s" % r["versions_kept"]}


if __name__ == "__main__":
    run("kv", measure, ["versions"])

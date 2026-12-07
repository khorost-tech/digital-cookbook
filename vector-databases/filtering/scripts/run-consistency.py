"""Ось consistency: PostgreSQL как источник правды и Qdrant как поисковая копия.

    python3 scripts/run-consistency.py          → fixtures/consistency.jsonl
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import stack  # noqa: E402
from scripts.common import outcome, run  # noqa: E402


def measure(name):
    if name == "ordering":
        return ordering()
    c = stack.fbench("consistency")
    d, o = c["dual"], c["outbox"]
    counter_ok = c["probe"]["equal"] == 0 and c["probe"]["one_changed"] == 1
    dual_ok = d["diverged"] == d["crashes"]
    outbox_ok = o["diverged"] == 0 and o["reapplied"] == o["relay_crashes"]
    return {"variant": "dual-vs-outbox", "probe": "1000 обновлений вектора, сбой на каждом 10-м: двойная запись (сбой между COMMIT "
                                                  "в PostgreSQL и upsert в Qdrant) и outbox (сбой между применением записи и её удалением)",
            "tool_cmd": stack.command("consistency"), "counter_probe": c["probe"], "counter_ok": counter_ok, "dual": d, "outbox": o, "dual_diverges_per_crash": dual_ok,
            "outbox_zero": outbox_ok, "outcome": outcome(counter_ok and dual_ok and outbox_ok),
            "detail": "двойная запись: %d сбоев — %d расхождений; outbox: %d сбоев ретранслятора, %d повторных применений — %d расхождений" % (
                d["crashes"], d["diverged"], o["relay_crashes"], o["reapplied"], o["diverged"])}


def ordering():
    o = stack.fbench("ordering")
    u, od, g = o["unordered"], o["ordered"], o["guarded"]
    gr, du = o["guarded-restart"], o["durable"]
    restart_breaks = gr["stale"] + gr["resurrected"] > 0
    durable_ok = du["stale"] == du["resurrected"] == du["missing"] == 0 and du["crashes"] > 0
    naive_breaks = u["stale"] > 0 and u["resurrected"] > 0
    ordered_ok = od["stale"] == od["resurrected"] == od["missing"] == 0
    guarded_ok = g["stale"] == g["resurrected"] == g["missing"] == 0 and g["skipped"] > 0
    return {"probe": "%d документов по 3 события (v3 — удаление у каждого пятого), %d событий outbox; беспорядок — перемешивание "
                     "и повтор каждого десятого v2 в конце; порядок — по outbox с откатом на 10 событий каждые 50; "
                     "защита — версия и надгробие удаления у ретранслятора" % (o["docs"], o["events"]),
            "tool_cmd": stack.command("ordering"), "unordered": u, "ordered": od, "guarded": g,
            "guarded_restart": gr, "durable": du, "restart_breaks": restart_breaks, "durable_ok": durable_ok,
            "naive_breaks": naive_breaks, "ordered_ok": ordered_ok, "guarded_ok": guarded_ok,
            "outcome": outcome(naive_breaks and ordered_ok and guarded_ok and restart_breaks and durable_ok),
            "detail": "без порядка: %d со старой версией, %d воскресших; по порядку с повторами: %d / %d; "
                      "с версией: %d / %d (пропущено %d устаревших); с версией в памяти и перезапуском: %d / %d; "
                      "с версией в PostgreSQL, перезапуском и %d сбоями между записью и фиксацией: %d / %d" % (
                          u["stale"], u["resurrected"], od["stale"], od["resurrected"], g["stale"], g["resurrected"], g["skipped"],
                          gr["stale"], gr["resurrected"], du["crashes"], du["stale"], du["resurrected"])}


if __name__ == "__main__":
    run("consistency", measure, ["dual-vs-outbox", "ordering"])

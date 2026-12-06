"""Оси стенда ml-retraining: печатает одну строку JSON {ось: {"actual": ..., ...}}.

Запускается интерпретатором /opt/ml (scikit-learn); DAG retrain гоняется через `airflow dags test`
с отдельной базой метаданных на каждый прогон — повторный прогон того же conf не видит прошлого.
"""

import json
import os
import shutil
import subprocess
import sys
import time

import numpy as np

sys.path.insert(0, "/opt/stand/stand")
import pipeline as pl  # noqa: E402

ds = pl.ds


def run_dag(name, conf):
    home = "/tmp/af-" + name
    shutil.rmtree(home, ignore_errors=True)
    shutil.rmtree(conf["out"], ignore_errors=True)
    env = dict(os.environ, AIRFLOW_HOME=home)
    subprocess.run(["airflow", "db", "migrate"], env=env, capture_output=True, check=True)
    p = subprocess.run(["airflow", "dags", "test", "retrain", "2026-10-18", "-c", json.dumps(conf)], env=env,
                       capture_output=True, text=True)
    return "state=success" in p.stdout + p.stderr, home


def read(out, name):
    path = os.path.join(out, name)
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def controls():
    env = dict(os.environ, AIRFLOW_HOME="/tmp/af-list")
    subprocess.run(["airflow", "db", "migrate"], env=env, capture_output=True, check=True)
    # Airflow 3: без --local список берётся из сериализованных в базе DAG, а их пишет dag-processor
    listed = "retrain" in subprocess.run(["airflow", "dags", "list", "--local"], env=env, capture_output=True, text=True).stdout
    # день без триггеров: среда, без дрейфа, мало новой разметки — ветка skip, выборка не строится
    quiet = 96
    t = pl.triggers(quiet)
    run_dag("quiet", {"trigger_day": quiet, "as_of": quiet, "train_end": 90, "feature_version": "v1", "out": "/tmp/runs/quiet"})
    skipped = read("/tmp/runs/quiet", "dataset.json") is None and read("/tmp/runs/quiet", "wait.json") is None
    # дрейф уже есть, разметки изменившегося трафика ещё нет: DAG ждёт, а не обучает
    run_dag("early", {"trigger_day": 110, "as_of": 110, "train_end": 110, "feature_version": "v1", "out": "/tmp/runs/early"})
    early_wait = read("/tmp/runs/early", "wait.json")
    waits = early_wait is not None and read("/tmp/runs/early", "dataset.json") is None and early_wait["triggers"]["drift"]
    return {"actual": {"dag_listed": listed, "no_trigger_day_skips_training": skipped and not (t["schedule"] or t["drift"] or t["labels"]),
                       "trigger_day_trains": read("/tmp/runs/a", "dataset.json") is not None,
                       "drift_without_ready_labels_waits": waits},
            "early_day": early_wait,
            "quiet_day_triggers": t, "versions": {"airflow": subprocess.run(["airflow", "version"], capture_output=True, text=True).stdout.strip().splitlines()[-1],
                                                  "sklearn": __import__("sklearn").__version__}}


def triggers(data, feats):
    rows = {d: pl.triggers(d, data, feats) for d in range(95, 120)}
    drift_days = [d for d, r in rows.items() if r["drift"]]
    first_drift = min((d for d in drift_days if d >= 100), default=None)
    learnable = None
    for e in range(100, 200):
        if int(((data["scheme"] == "card_testing") & (data["label_at"] < ds.START + e * ds.DAY)).sum()) >= 50:
            learnable = e
            break
    mondays = [d for d, r in rows.items() if r["schedule"]]
    first_labels = min((d for d, r in rows.items() if r["labels"]), default=None)
    return {"actual": {"drift_first_by_110": (first_drift or 999) <= 110,
                       "schedule_fires_mondays_only": all(pl.weekday(d) == 0 for d in mondays) and len(mondays) > 0,
                       "card_testing_labels_50_after_day_125": (learnable or 0) > 125,
                       "drift_before_learnable_labels_by_14_days": first_drift is not None and learnable is not None
                       and learnable - first_drift >= 14},
            "first_drift_day": first_drift, "drift_days": drift_days, "learnable_day": learnable, "mondays": mondays,
            "first_labels_trigger_day": first_labels}


def evaluation():
    e, s, c, dcs = read("/tmp/runs/a", "evaluation.json"), read("/tmp/runs/a", "shadow.json"), read("/tmp/runs/a", "canary.json"), \
        read("/tmp/runs/a", "decision.json")
    ch, cd = e["metrics"]["champion"], e["metrics"]["candidate"]
    ds_a = read("/tmp/runs/a", "dataset.json")
    data, _ = pl.load("v1")
    cal = pl.calibration_users()[data["user"]]
    a_cal = ds_a["rows"] == int(((data["day"] < 112) & ~cal).sum())
    return {"actual": {"candidate_better_on_average": cd["recall"] > ch["recall"],
                       "candidate_worse_on_takeover": cd["by_scheme"]["takeover"] < ch["by_scheme"]["takeover"],
                       "average_gate_passes": e["gates"]["average"], "per_segment_gate_blocks": not e["gates"]["per_segment"],
                       "promoted": dcs["promote"], "shadow_agreement_over_98pct": s["agreement"] > 0.98,
                       "shadow_flag_overlap_under_50pct": s["flag_overlap"] < 0.5,
                       "canary_fraud_known_7d_under_20": c["fraud_known_after_days"]["7"] < 20,
                       "positives_reported": all(v > 0 for v in e["positives"].values()),
                       "fixed_threshold": {"champion_flag_share_within_0_5_to_2pct": 0.005 <= e["fixed_threshold"]["champion"]["flag_share"] <= 0.02,
                                           "candidate_flag_share_off_1pct": abs(e["fixed_threshold"]["candidate"]["flag_share"] - 0.01) > 0.001,
                                           "candidate_worse_on_takeover": e["fixed_threshold"]["candidate"]["by_scheme"]["takeover"]
                                           < e["fixed_threshold"]["champion"]["by_scheme"]["takeover"]},
                       "calibration_users_excluded_from_training": a_cal,
                       "labels": {"holdout_unlabeled_at_170": e["labels"]["unlabeled_at_170"] > 0,
                                  "holdout_matured_by_180": e["labels"]["matured_day"] <= 180},
                       "user_bootstrap": {"takeover_delta_ci_below_0": e["user_bootstrap_ci95"]["takeover"][1] < 0,
                                          "card_testing_delta_ci_above_0": e["user_bootstrap_ci95"]["card_testing"][0] > 0}},
            "evaluation": e, "shadow": s, "canary": c}


def reproducibility():
    run_dag("b", {"trigger_day": 119, "as_of": 170, "train_end": 112, "feature_version": "v1", "out": "/tmp/runs/b"})
    run_dag("c", {"trigger_day": 119, "as_of": 160, "train_end": 112, "feature_version": "v1", "out": "/tmp/runs/c"})
    a, b, c = (read("/tmp/runs/" + k, "dataset.json") for k in "abc")
    with open("/tmp/runs/a/model.pkl", "rb") as f:
        ma = f.read()
    with open("/tmp/runs/b/model.pkl", "rb") as f:
        mb = f.read()
    return {"actual": {"same_conf_same_dataset": a["sha256"] == b["sha256"], "same_conf_same_model": ma == mb,
                       "earlier_as_of_other_dataset": c["sha256"] != a["sha256"]},
            "fraud_labels": {"as_of_170": a["fraud"], "as_of_160": c["fraud"], "true": a["true_fraud"]},
            "pending_fraud": {"as_of_170": a["pending_fraud"], "as_of_160": c["pending_fraud"]}}


def rollback():
    """Выкатили кандидата вместе с признаками v2, откатываем: только модель — и модель вместе с признаками."""
    data, f1 = pl.load("v1")
    _, f2 = pl.load("v2")
    champ = pl.champion("v1")
    h = (data["day"] >= pl.HOLDOUT[0]) & (data["day"] < pl.HOLDOUT[1])
    before = champ.predict_proba(pl.matrix(f1, h))[:, 1]
    thr = pl.at_budget(before)
    model_only = champ.predict_proba(pl.matrix(f2, h))[:, 1]
    full = champ.predict_proba(pl.matrix(f1, h))[:, 1]
    flips = int(((model_only > thr) != (before > thr)).sum())
    fr = data["fraud"][h] == 1
    return {"actual": {"model_only_rollback_flips": flips > 0, "full_rollback_flips": int(((full > thr) != (before > thr)).sum())},
            "requests": int(h.sum()), "model_only_flipped": flips,
            "fraud_caught": {"before": int(((before > thr) & fr).sum()), "model_only_rollback": int(((model_only > thr) & fr).sum())}}


def main():
    t0 = time.time()
    ok, _ = run_dag("a", {"trigger_day": 119, "as_of": 170, "train_end": 112, "feature_version": "v1", "out": "/tmp/runs/a"})
    if not ok:
        raise SystemExit("DAG retrain не завершился успешно")
    data, feats = pl.load("v1")
    res = {"controls": controls(), "triggers": triggers(data, feats), "evaluation": evaluation(),
           "reproducibility": reproducibility(), "rollback": rollback()}
    res["controls"]["total_s~"] = round(time.time() - t0, 1)
    print(json.dumps(res, ensure_ascii=False, default=float))


if __name__ == "__main__":
    main()

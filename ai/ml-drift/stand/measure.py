"""Оси стенда ml-drift: печатает одну строку JSON {ось: {"actual": ..., ...}} и пишет метрики
по дням в OpenMetrics для загрузки в Prometheus (/work/out/metrics.om).

Опорное окно — дни обучения 30–74, после прогрева истории (у признаков за 30 дней в первые дни
пропуски); окно со днями прогрева проверяется отдельно. Наблюдение — дни 75–119. Сдвиги датасета: новый сегмент
с дня 100, новая схема мошенничества с дня 105. Дни 75–99 — без сдвигов: тревога там ложная.
"""

import datetime as dt
import json
import sys
import time
import warnings

import numpy as np

sys.path.insert(0, "/work/dataset")
import dataset as ds  # noqa: E402
import train as tr  # noqa: E402

warnings.filterwarnings("ignore")
DAY = ds.DAY
REF = (30, 75)
REF_WITH_WARMUP = (0, 75)
WATCH = range(75, 120)
CLEAN = range(75, 100)
PSI_ALARM = 0.1
FEATURES = ds.FEATURES


def weekday(day):
    return (4 + day) % 7          # 01.05.2026 — пятница


def edges(ref):
    ref = ref[~np.isnan(ref)]
    e = np.unique(np.quantile(ref, np.linspace(0, 1, 11)))
    return e[1:-1]


def psi(ref, cur, cut):
    """PSI по децилям опорного окна плюс отдельная корзина пропусков."""
    def dist(x):
        nan = np.isnan(x)
        h = np.bincount(np.searchsorted(cut, x[~nan], "right"), minlength=len(cut) + 1).astype(float)
        h = np.append(h, nan.sum())
        return (h + 1e-4) / (h.sum() + 1e-4 * len(h))
    p, q = dist(ref), dist(cur)
    return float(np.sum((q - p) * np.log(q / p)))


def first(days, pred):
    for d in days:
        if pred(d):
            return d
    return None


def controls(data, feats):
    ref_m = (data["day"] >= REF[0]) & (data["day"] < REF[1])
    rng = np.random.default_rng(3)
    x = feats["amount"][ref_m]
    half = rng.permutation(len(x))
    same = psi(x[half[: len(x) // 2]], x[half[len(x) // 2:]], edges(x))
    shifted = psi(x, x * 1.5, edges(x))
    return {"actual": {"psi_same_distribution_under_0_01": same < 0.01, "psi_shift_detected": shifted > PSI_ALARM,
                       "reference_days": [REF[0], REF[1] - 1], "watch_days": [WATCH[0], WATCH[-1]]},
            "psi_same": round(same, 6), "psi_shifted": round(shifted, 4)}


def daily_signals(data, feats, model, thr, ref=REF):
    ref_m = (data["day"] >= ref[0]) & (data["day"] < ref[1])
    X = np.column_stack([feats[k] for k in FEATURES])
    score = model.predict_proba(X)[:, 1]
    cuts = {k: edges(feats[k][ref_m]) for k in FEATURES}
    s_cut = edges(score[ref_m])
    lo = {k: np.nanmin(feats[k][ref_m]) for k in FEATURES}
    hi = {k: np.nanmax(feats[k][ref_m]) for k in FEATURES}
    ref_flag = float((score[ref_m] > thr).mean())
    rows = {}
    for d in WATCH:
        day_m = data["day"] == d
        week_m = (data["day"] > d - 7) & (data["day"] <= d)
        same_wd = ref_m & (np.array([weekday(x) for x in range(ds.DAYS)])[data["day"]] == weekday(d))
        r = {"psi_daily": {k: psi(feats[k][ref_m], feats[k][day_m], cuts[k]) for k in FEATURES},
             "psi_weekly": {k: psi(feats[k][ref_m], feats[k][week_m], cuts[k]) for k in FEATURES},
             "psi_weekday": {k: psi(feats[k][same_wd], feats[k][day_m], edges(feats[k][same_wd])) for k in FEATURES},
             "null_share": {k: float(np.isnan(feats[k][day_m]).mean()) for k in FEATURES},
             "out_of_range": {k: float(((feats[k][day_m] < lo[k]) | (feats[k][day_m] > hi[k])).mean()) for k in FEATURES},
             "score_psi": psi(score[ref_m], score[day_m], s_cut),
             "flag_rate": float((score[day_m] > thr).mean())}
        rows[d] = r
    return rows, score, ref_flag


def seasonality(rows, warm_rows):
    def alarms(kind):
        return [d for d in WATCH if max(rows[d][kind].values()) > PSI_ALARM]
    out = {}
    for kind in ("psi_daily", "psi_weekly", "psi_weekday"):
        a = alarms(kind)
        out[kind] = {"false_alarms": sum(1 for d in a if d in CLEAN), "first_after_100": first(range(100, 120), lambda d: d in a)}
    fa = [d for d in alarms("psi_daily") if d in CLEAN]
    warm = [d for d in CLEAN if max(warm_rows[d]["psi_daily"].values()) > PSI_ALARM]
    ev = evidently_seasonality(DATA, FEATS)
    worst = {}
    for d in warm:
        k = max(warm_rows[d]["psi_daily"], key=warm_rows[d]["psi_daily"].get)
        worst[k] = worst.get(k, 0) + 1
    return {"actual": {"warmup_reference_alarms_every_clean_day": len(warm) == len(CLEAN),
                       "psi_daily_false_alarms": out["psi_daily"]["false_alarms"],
                       "evidently_daily_false_alarms_present": len(ev["false_alarm_days"]) > 0,
                       "evidently_flags_every_weekend": set(ev["weekend_days"]) <= set(ev["false_alarm_days"]),
                       "evidently_flags_weekdays_too": any(weekday(d) not in (5, 6) for d in ev["false_alarm_days"]),
                       "evidently_weekday_reference_false_alarms": ev["false_alarms_weekday_ref"],
                       "weekday_reference_false_alarms": out["psi_weekday"]["false_alarms"],
                       "weekday_reference_detects_by_110": (out["psi_weekday"]["first_after_100"] or 999) <= 110},
            "detectors": out, "daily_false_alarm_days": fa, "threshold": PSI_ALARM,
            "warmup_reference": {"false_alarms": len(warm), "worst_feature_days": worst}, "evidently": ev}


def proxies(data, feats, rows, score, thr, ref_flag):
    """Какой сигнал первым замечает сдвиг — и замечает ли новую схему мошенничества по входам вообще."""
    input_day = first(range(100, 120), lambda d: max(rows[d]["psi_weekday"].values()) > PSI_ALARM)
    score_day = first(range(100, 120), lambda d: rows[d]["score_psi"] > PSI_ALARM)
    flag_day = first(range(100, 120), lambda d: not (0.5 * ref_flag <= rows[d]["flag_rate"] <= 2 * ref_flag))
    oor_day = first(range(100, 120), lambda d: max(rows[d]["out_of_range"].values()) > 0.01)
    # только новая схема: дни 105–119 без нового сегмента — видна ли она по входам
    ref_m = (data["day"] >= REF[0]) & (data["day"] < REF[1])
    scheme_only = {}
    for d in range(105, 120):
        m = (data["day"] == d) & ~((data["segment"] == "digital") & (data["scheme"] == "normal"))
        same_wd = ref_m & (np.array([weekday(x) for x in range(ds.DAYS)])[data["day"]] == weekday(d))
        scheme_only[d] = max(psi(feats[k][same_wd], feats[k][m], edges(feats[k][same_wd])) for k in FEATURES)
    ct = data["scheme"] == "card_testing"
    to = (data["scheme"] == "takeover") & (data["day"] >= 90)
    flagged = score > thr
    recall_ct = float(flagged[ct].mean())
    recall_to = float(flagged[to].mean())
    return {"actual": {"input_psi_first_by_110": (input_day or 999) <= 110,
                       "input_before_score": (input_day or 999) < (score_day or 999),
                       "scheme_alone_invisible_to_inputs": max(scheme_only.values()) <= PSI_ALARM,
                       "card_testing_recall_below_0_3": recall_ct < 0.3, "takeover_recall_above_0_6": recall_to > 0.6},
            "first_alarm_day": {"input_psi": input_day, "score_psi": score_day, "flag_rate": flag_day, "out_of_range": oor_day},
            "scheme_only_max_psi": round(max(scheme_only.values()), 4), "recall": {"card_testing": round(recall_ct, 4),
                                                                                "takeover_prod": round(recall_to, 4)}}


def label_lag(data, score, thr):
    """Качество по разметке, известной на день e: окно первой недели новой схемы, дни 105–111."""
    flagged = score > thr
    val = (data["day"] >= 75) & (data["day"] < 90) & (data["fraud"] == 1)
    base_recall = float(flagged[val].mean())
    w = (data["day"] >= 105) & (data["day"] < 112) & (data["fraud"] == 1)
    alarm, series = None, {}
    for e in range(105, 200):
        known = w & (data["label_at"] < ds.START + e * DAY)
        n = int(known.sum())
        rec = float(flagged[known].mean()) if n else None
        series[e] = {"known": n, "recall": rec}
        if alarm is None and n >= 20 and rec is not None and rec < base_recall - 0.15:
            alarm = e
    known_119 = series[119]["known"] / max(1, int(w.sum()))
    legit_known_day = first(range(105, 260), lambda e: ((data["day"] == 105) & (data["fraud"] == 0)
                                                        & (data["label_at"] < ds.START + e * DAY)).any())
    return {"actual": {"quality_alarm_10_plus_days_after_105": (alarm or 999) >= 115,
                       "window_labels_known_by_119_under_60pct": known_119 < 0.6,
                       "precision_unknowable_before_day_165": (legit_known_day or 999) >= 165},
            "base_recall": round(base_recall, 4), "quality_alarm_day": alarm, "window_fraud": int(w.sum()),
            "known_share_day_119": round(known_119, 4), "first_legit_label_day_for_105": legit_known_day,
            "recall_as_of": {str(e): series[e] for e in (112, 115, 119, 125, 135, 150, 170)}}


def evidently_drifted(data, feats, ref_m, cur_m):
    import pandas as pd
    from evidently import DataDefinition, Dataset, Report
    from evidently.presets import DataDriftPreset
    dd = DataDefinition(numerical_columns=FEATURES)

    def frame(m):
        return Dataset.from_pandas(pd.DataFrame({k: feats[k][m] for k in FEATURES}), data_definition=dd)
    snap = Report([DataDriftPreset()]).run(current_data=frame(cur_m), reference_data=frame(ref_m)).dict()
    return sorted(m["config"]["column"] for m in snap["metrics"]
                  if m["config"]["type"].endswith("ValueDrift") and float(m["value"]) > m["config"]["threshold"])


def evidently_seasonality(data, feats):
    """Evidently по умолчанию на суточных окнах чистых дней: против всего опорного окна и против того же дня недели."""
    ref_m = (data["day"] >= REF[0]) & (data["day"] < REF[1])
    wd = np.array([weekday(x) for x in range(ds.DAYS)])[data["day"]]
    whole, same = {}, {}
    for d in CLEAN:
        cur = data["day"] == d
        whole[d] = evidently_drifted(data, feats, ref_m, cur)
        same[d] = evidently_drifted(data, feats, ref_m & (wd == weekday(d)), cur)
    fa = [d for d in CLEAN if whole[d]]
    return {"false_alarm_days": fa, "false_alarms_weekday_ref": sum(1 for d in CLEAN if same[d]),
            "columns": sorted({c for d in fa for c in whole[d]}), "weekend_days": [d for d in CLEAN if weekday(d) in (5, 6)]}


def evidently_check(data, feats):
    import pandas as pd
    from evidently import DataDefinition, Dataset, Report
    from evidently.presets import DataDriftPreset
    ref_m = (data["day"] >= REF[0]) & (data["day"] < REF[1])
    dd = DataDefinition(numerical_columns=FEATURES)

    def frame(m):
        return pd.DataFrame({k: feats[k][m] for k in FEATURES})
    ref = Dataset.from_pandas(frame(ref_m), data_definition=dd)
    out = {}
    for d in (92, 96, 110, 115):
        snap = Report([DataDriftPreset()]).run(current_data=Dataset.from_pandas(frame(data["day"] == d), data_definition=dd),
                                               reference_data=ref).dict()
        cols = {}
        for m in snap["metrics"]:
            if m["config"]["type"].endswith("ValueDrift"):
                cols[m["config"]["column"]] = {"value": round(float(m["value"]), 4), "method": m["config"]["method"],
                                               "threshold": m["config"]["threshold"]}
        out[d] = {"drifted": sorted(k for k, v in cols.items() if v["value"] > v["threshold"]), "columns": cols}
    return {"actual": {"clean_weekend_92_drifted": out[92]["drifted"], "clean_weekday_96_drifted": out[96]["drifted"],
                       "day_115_drift_found": len(out[115]["drifted"]) > 0, "method": sorted({v["method"] for v in out[110]["columns"].values()})},
            "by_day": {str(k): v for k, v in out.items()}}


def openmetrics(rows, path):
    """Метрики модели по дням с отметкой времени полудня дня — для promtool tsdb create-blocks-from openmetrics."""
    lines = ["# HELP model_feature_psi PSI признака против опорного окна того же дня недели",
             "# TYPE model_feature_psi gauge"]
    for d in WATCH:
        ts = ds.START + d * DAY + 12 * 3600
        for k, v in rows[d]["psi_weekday"].items():
            lines.append('model_feature_psi{model="fraud",feature="%s",reference="weekday"} %.6f %d' % (k, v, ts))
    lines += ["# HELP model_flag_rate доля флагов за день", "# TYPE model_flag_rate gauge"]
    for d in WATCH:
        lines.append('model_flag_rate{model="fraud"} %.6f %d' % (rows[d]["flag_rate"], ds.START + d * DAY + 12 * 3600))
    lines.append("# EOF")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


def main():
    t0 = time.time()
    global DATA, FEATS
    data, _ = ds.generate()
    feats = ds.reference_features(data)
    DATA, FEATS = data, feats
    model = tr.train(data, feats)
    thr = tr.threshold(model, data, feats)
    rows, score, ref_flag = daily_signals(data, feats, model, thr)
    warm_rows, _, _ = daily_signals(data, feats, model, thr, ref=REF_WITH_WARMUP)
    res = {"controls": controls(data, feats), "seasonality": seasonality(rows, warm_rows),
           "proxies": proxies(data, feats, rows, score, thr, ref_flag), "label_lag": label_lag(data, score, thr),
           "evidently": evidently_check(data, feats)}
    openmetrics(rows, "/work/out/metrics.om")
    expect = first(range(100, 120), lambda d: max(rows[d]["psi_weekday"].values()) > PSI_ALARM)
    res["metrics_expected"] = {"first_alarm_day": expect, "start": ds.START, "threshold": PSI_ALARM,
                               "first_alarm_iso": dt.datetime.fromtimestamp(ds.START + expect * DAY + 12 * 3600,
                                                                            dt.timezone.utc).isoformat() if expect else None}
    res["controls"]["total_s~"] = round(time.time() - t0, 1)
    res["controls"]["versions"] = {"evidently": __import__("evidently").__version__, "sklearn": __import__("sklearn").__version__}
    print(json.dumps(res, ensure_ascii=False, default=float))


DATA = FEATS = None

if __name__ == "__main__":
    main()

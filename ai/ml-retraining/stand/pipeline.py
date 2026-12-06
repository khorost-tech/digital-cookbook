"""Шаги переобучения — чистые функции над датасетом серии; их вызывают задачи DAG retrain.

Каждый шаг читает и пишет файлы в каталоге прогона: выборка и модель — с хешами, отчёты — JSON.
Время — день датасета (день 0 — 01.05.2026); «на день e» значит: известно всё, что пришло до e.
"""

import hashlib
import json
import os
import pickle
import sys

import numpy as np

sys.path.insert(0, "/opt/stand/dataset")
import dataset as ds  # noqa: E402

DAY = ds.DAY
FLAG_SHARE = 0.01
HOLDOUT = (112, 120)          # отложенные дни: на них — оценка, тень и канарейка
PSI_ALARM = 0.1
CHAMPION_DAYS = (0, 75)
CALIB_SHARE = 0.10            # пользователи для порога кандидата: из обучения кандидата исключены
READY_LABELS = 50             # барьер готовности: известных меток мошенничества за 14 дней до train_end


def calibration_users():
    return np.random.default_rng(5).random(ds.N_USERS) < CALIB_SHARE


def ready(as_of, train_end, data=None):
    """Готовность разметки: сколько мошенничества последних 14 дней обучения известно на день as_of."""
    if data is None:
        data, _ = load()
    m = (data["day"] >= train_end - 14) & (data["day"] < train_end) & (data["fraud"] == 1) & \
        (data["label_at"] < ds.START + as_of * DAY)
    n = int(m.sum())
    return {"as_of": as_of, "train_end": train_end, "recent_fraud_labels": n, "ready": n >= READY_LABELS}


def load(feature_version="v1"):
    data, _ = ds.generate()
    feats = ds.reference_features(data)
    if feature_version == "v2":
        # версия 2 определения признака: средняя за 14 дней вместо 30
        feats["amount_avg_30d"] = avg_window(data, 14)
        feats["amount_ratio"] = data["amount"] / feats["amount_avg_30d"]
    return data, feats


def avg_window(data, days):
    out = np.full(len(data["ts"]), np.nan)
    for u in np.unique(data["user"]):
        idx = np.flatnonzero(data["user"] == u)
        ts, amt = data["ts"][idx], data["amount"][idx]
        csum = np.concatenate([[0.0], np.cumsum(amt)])
        pos = np.arange(len(idx))
        lo = np.searchsorted(ts, ts - days * DAY, "left")
        cnt = pos - lo
        with np.errstate(invalid="ignore", divide="ignore"):
            out[idx] = np.where(cnt > 0, (csum[pos] - csum[lo]) / np.maximum(cnt, 1), np.nan)
    return out


def matrix(feats, m):
    return np.column_stack([feats[k][m] for k in ds.FEATURES])


def fit(X, y):
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(max_iter=150, learning_rate=0.1, early_stopping=False, random_state=0).fit(X, y)


def known_label(data, as_of):
    """Метка «на день as_of». Состояний три: fraud (chargeback пришёл), legit (окно chargeback закрыто),
    pending (окно ещё открыто). Стенд упрощает: pending считается легитимным — это шум метки, а не утечка."""
    return ((data["fraud"] == 1) & (data["label_at"] < ds.START + as_of * DAY)).astype(int)


def sha(arr_bytes):
    return hashlib.sha256(arr_bytes).hexdigest()


def weekday(day):
    return (4 + day) % 7


def edges(ref):
    ref = ref[~np.isnan(ref)]
    return np.unique(np.quantile(ref, np.linspace(0, 1, 11)))[1:-1]


def psi(ref, cur, cut):
    def dist(x):
        nan = np.isnan(x)
        h = np.bincount(np.searchsorted(cut, x[~nan], "right"), minlength=len(cut) + 1).astype(float)
        h = np.append(h, nan.sum())
        return (h + 1e-4) / (h.sum() + 1e-4 * len(h))
    p, q = dist(ref), dist(cur)
    return float(np.sum((q - p) * np.log(q / p)))


def triggers(as_of, data=None, feats=None):
    """Три триггера на день as_of: расписание (понедельник), дрейф входов за вчера, накопленная разметка."""
    if data is None:
        data, feats = load()
    ref = (data["day"] >= 30) & (data["day"] < 75)
    wd = np.array([weekday(x) for x in range(ds.DAYS)])[data["day"]]
    yday = as_of - 1
    cur = data["day"] == yday
    same = ref & (wd == weekday(yday))
    drift = max(psi(feats[k][same], feats[k][cur], edges(feats[k][same])) for k in ds.FEATURES) if yday < ds.DAYS else None
    cut = ds.START + as_of * DAY
    new_labels = int(((data["fraud"] == 1) & (data["label_at"] < cut) & (data["day"] >= CHAMPION_DAYS[1])).sum())
    scheme_labels = int(((data["scheme"] == "card_testing") & (data["label_at"] < cut)).sum())
    return {"as_of": as_of, "schedule": weekday(as_of) == 0, "drift": drift is not None and drift > PSI_ALARM,
            "drift_psi": None if drift is None else round(drift, 4), "labels": new_labels >= 200, "new_fraud_labels": new_labels,
            "card_testing_labels": scheme_labels}


def build_dataset(out, as_of, train_end, feature_version="v1"):
    """Выборка: платежи дней 0..train_end-1, метки — известные на день as_of."""
    data, feats = load(feature_version)
    m = (data["day"] < train_end) & ~calibration_users()[data["user"]]
    X, y = matrix(feats, m), known_label(data, as_of)[m]
    np.save(os.path.join(out, "X.npy"), X)
    np.save(os.path.join(out, "y.npy"), y)
    digest = sha(X.tobytes() + y.tobytes())
    cut = ds.START + as_of * DAY
    pending = m & (data["label_at"] >= cut)
    info = {"as_of": as_of, "train_end": train_end, "feature_version": feature_version, "rows": int(m.sum()),
            "fraud": int(y.sum()), "true_fraud": int(data["fraud"][m].sum()), "pending": int(pending.sum()),
            "pending_fraud": int((pending & (data["fraud"] == 1)).sum()), "sha256": digest}
    with open(os.path.join(out, "dataset.json"), "w") as f:
        json.dump(info, f)
    return info


def train(out):
    X, y = np.load(os.path.join(out, "X.npy")), np.load(os.path.join(out, "y.npy"))
    model = fit(X, y)
    with open(os.path.join(out, "model.pkl"), "wb") as f:
        pickle.dump(model, f)
    return {"model_sha256": sha(pickle.dumps(model))}


def champion(feature_version="v1"):
    data, feats = load(feature_version)
    m = (data["day"] >= CHAMPION_DAYS[0]) & (data["day"] < CHAMPION_DAYS[1])
    return fit(matrix(feats, m), data["fraud"][m])


def at_budget(scores):
    """Порог под бюджет флагов: 1 % трафика окна."""
    return float(np.quantile(scores, 1 - FLAG_SHARE))


def evaluate(out, feature_version="v1"):
    """Отложенные дни 112–119 с полной разметкой. Два режима порога:
    recall@1% — порог по квантилю самого окна (сравнение ранжирования, будущий квантиль в проде неизвестен);
    фиксированный — порог выбран до выкатки: чемпион — по своей валидации 75–89, кандидат — по трафику 100–111
    пользователей калибровки, исключённых из его обучения. Разметка окна — окончательная: оценка ретроспективная,
    после созревания окна (на день 170, когда обучен кандидат, окно размечено не целиком — это тоже меряется)."""
    data, feats = load(feature_version)
    with open(os.path.join(out, "model.pkl"), "rb") as f:
        cand = pickle.load(f)
    champ = champion("v1")
    _, feats_v1 = load("v1")
    h = (data["day"] >= HOLDOUT[0]) & (data["day"] < HOLDOUT[1])
    fr = data["fraud"][h] == 1
    sch = data["scheme"][h]
    calib = calibration_users()[data["user"]]
    pre = {"champion": (data["day"] >= 75) & (data["day"] < 90),
           "candidate": (data["day"] >= 100) & (data["day"] < 112) & calib}
    res, fixed, flags, scores = {}, {}, {}, {}
    for name, model, fx in (("champion", champ, feats_v1), ("candidate", cand, feats)):
        s_ = model.predict_proba(matrix(fx, h))[:, 1]
        scores[name] = s_
        flag = s_ > at_budget(s_)
        flags[name] = flag
        res[name] = {"recall": round(float(flag[fr].mean()), 4),
                     "by_scheme": {k: round(float(flag[fr & (sch == k)].mean()), 4) for k in ("takeover", "card_testing")},
                     "flags": int(flag.sum())}
        thr = at_budget(model.predict_proba(matrix(fx, pre[name]))[:, 1])
        ff = s_ > thr
        fixed[name] = {"flag_share": round(float(ff.mean()), 5), "recall": round(float(ff[fr].mean()), 4),
                       "by_scheme": {k: round(float(ff[fr & (sch == k)].mean()), 4) for k in ("takeover", "card_testing")}}
    c, n = res["champion"], res["candidate"]
    worst = min(n["by_scheme"][k] - c["by_scheme"][k] for k in n["by_scheme"])
    gates = {"average": n["recall"] >= c["recall"], "per_segment": worst >= -0.05}
    positives = {k: int((fr & (sch == k)).sum()) for k in ("takeover", "card_testing")}
    # бутстреп по пользователям: платежи одного пользователя (эпизод мошенничества) не независимы;
    # в каждом повторении порог 1 % каждой модели пересчитывается по перевыборке — интервал для разницы recall@1%
    rng = np.random.default_rng(11)
    users = data["user"][h]
    uniq = np.unique(users)
    idx_by_user = {u: np.flatnonzero(users == u) for u in uniq}
    deltas = {k: [] for k in positives}
    for _ in range(1000):
        pick = np.concatenate([idx_by_user[u] for u in rng.choice(uniq, len(uniq), replace=True)])
        fl = {name: scores[name][pick] > at_budget(scores[name][pick]) for name in scores}
        for k in positives:
            m_ = fr[pick] & (sch[pick] == k)
            if m_.sum():
                deltas[k].append(float(fl["candidate"][m_].mean() - fl["champion"][m_].mean()))
    ci = {k: [round(float(np.quantile(v, 0.025)), 4), round(float(np.quantile(v, 0.975)), 4)] for k, v in deltas.items()}
    # разметка окна: на день 170 (обучение кандидата) и когда она созревает целиком
    unl = h & (data["label_at"] >= ds.START + 170 * DAY)
    matured = int(np.ceil((data["label_at"][h].max() - ds.START) / DAY))
    labels = {"unlabeled_at_170": int(unl.sum()), "unlabeled_fraud_at_170": int((unl & (data["fraud"] == 1)).sum()),
              "payments": int(h.sum()), "matured_day": matured}
    report = {"metrics": res, "gates": gates, "worst_segment_delta": round(worst, 4), "promote": all(gates.values()),
              "positives": positives, "fixed_threshold": fixed, "user_bootstrap_ci95": ci, "users": int(len(uniq)),
              "labels": labels, "calibration_users": int(calibration_users().sum())}
    with open(os.path.join(out, "evaluation.json"), "w") as f:
        json.dump(report, f)
    return report


def shadow(out, feature_version="v1"):
    """Тень: кандидат считает рядом с чемпионом на тех же платежах, ответ отдаёт чемпион; разметки ещё нет."""
    data, feats = load(feature_version)
    _, feats_v1 = load("v1")
    with open(os.path.join(out, "model.pkl"), "rb") as f:
        cand = pickle.load(f)
    champ = champion("v1")
    h = (data["day"] >= HOLDOUT[0]) & (data["day"] < HOLDOUT[1])
    sc, sn = champ.predict_proba(matrix(feats_v1, h))[:, 1], cand.predict_proba(matrix(feats, h))[:, 1]
    fc, fn = sc > at_budget(sc), sn > at_budget(sn)
    seg = data["segment"][h]
    rep = {"agreement": round(float((fc == fn).mean()), 6), "flag_overlap": round(float((fc & fn).sum() / max(1, fc.sum())), 4),
           "flags_digital_share": {"champion": round(float((fc & (seg == "digital")).sum() / fc.sum()), 4),
                                   "candidate": round(float((fn & (seg == "digital")).sum() / fn.sum()), 4)},
           "labels_known_at_end": int(((data["fraud"] == 1) & h & (data["label_at"] < ds.START + HOLDOUT[1] * DAY)).sum())}
    with open(os.path.join(out, "shadow.json"), "w") as f:
        json.dump(rep, f)
    return rep


def canary(out, share=0.05, feature_version="v1"):
    """Доступность обратной связи для канарейки: если 5 % пользователей обслуживать кандидатом в дни 112–118,
    сколько мошенничества этой доли будет размечено через 7, 14, 30 и 60 дней. Предсказания кандидата здесь
    не вызываются — это расчёт задержки разметки, а не прогон канарейки."""
    data, _ = load(feature_version)
    rng = np.random.default_rng(7)
    arm = rng.random(ds.N_USERS) < share
    h = (data["day"] >= HOLDOUT[0]) & (data["day"] < HOLDOUT[1] - 1) & arm[data["user"]]
    fr = h & (data["fraud"] == 1)
    after = {str(d): int((fr & (data["label_at"] < ds.START + (HOLDOUT[1] - 1 + d) * DAY)).sum()) for d in (7, 14, 30, 60)}
    rep = {"users": int(arm.sum()), "payments": int(h.sum()), "fraud_total": int(fr.sum()), "fraud_known_after_days": after}
    with open(os.path.join(out, "canary.json"), "w") as f:
        json.dump(rep, f)
    return rep

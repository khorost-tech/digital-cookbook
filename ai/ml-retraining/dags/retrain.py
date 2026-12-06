"""DAG retrain: триггер и готовность разметки → выборка → обучение → оценка по сегментам → тень → канарейка → решение.

Задачи обучения выполняются в отдельном окружении /opt/ml (ExternalPythonOperator): версии numpy и
scikit-learn задачи не зависят от зависимостей самого Airflow. Параметры прогона — в conf:
trigger_day (день проверки триггеров — последний день трафика), as_of (день, на который известна разметка),
train_end, feature_version, out (каталог прогона).
"""

import pendulum
from airflow.sdk import dag, task

ML = "/opt/ml/bin/python"


@dag(dag_id="retrain", schedule=None, start_date=pendulum.datetime(2026, 5, 1, tz="UTC"), catchup=False,
     params={"trigger_day": 119, "as_of": 170, "train_end": 112, "feature_version": "v1", "out": "/tmp/runs/default"})
def retrain():
    @task.external_python(python=ML, expect_airflow=False)
    def check_triggers(trigger_day, as_of, train_end):
        import sys
        sys.path.insert(0, "/opt/stand/stand")
        import pipeline
        # триггеры — на день trigger_day (последний день трафика), готовность разметки — на день as_of
        return {"triggers": pipeline.triggers(int(trigger_day)), "ready": pipeline.ready(int(as_of), int(train_end))}

    @task.branch
    def decide(t):
        # триггер говорит «пора», барьер готовности — «есть на чём»: без разметки изменившегося трафика ждём
        tr = t["triggers"]
        if not (tr["schedule"] or tr["drift"] or tr["labels"]):
            return "skip"
        return "build_dataset" if t["ready"]["ready"] else "wait_labels"

    @task
    def skip():
        return "триггеров нет"

    @task
    def wait_labels(out, t):
        import json
        import os
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "wait.json"), "w") as f:
            json.dump(t, f)
        return "ждём разметку"

    @task.external_python(python=ML, expect_airflow=False)
    def build_dataset(out, as_of, train_end, feature_version):
        import os
        import sys
        sys.path.insert(0, "/opt/stand/stand")
        import pipeline
        os.makedirs(out, exist_ok=True)
        return pipeline.build_dataset(out, int(as_of), int(train_end), feature_version)

    @task.external_python(python=ML, expect_airflow=False)
    def train_candidate(out, _dataset):
        import sys
        sys.path.insert(0, "/opt/stand/stand")
        import pipeline
        return pipeline.train(out)

    @task.external_python(python=ML, expect_airflow=False)
    def evaluate(out, feature_version, _model):
        import sys
        sys.path.insert(0, "/opt/stand/stand")
        import pipeline
        return pipeline.evaluate(out, feature_version)

    @task.external_python(python=ML, expect_airflow=False)
    def shadow(out, feature_version, _model):
        import sys
        sys.path.insert(0, "/opt/stand/stand")
        import pipeline
        return pipeline.shadow(out, feature_version)

    @task.external_python(python=ML, expect_airflow=False)
    def canary(out, feature_version, _model):
        import sys
        sys.path.insert(0, "/opt/stand/stand")
        import pipeline
        return pipeline.canary(out, 0.05, feature_version)

    @task
    def promote(out, report, shadow_report, canary_report):
        import json
        import os
        decision = {"promote": report["promote"], "gates": report["gates"], "shadow_agreement": shadow_report["agreement"],
                    "canary_fraud_known_7d": canary_report["fraud_known_after_days"]["7"]}
        with open(os.path.join(out, "decision.json"), "w") as f:
            json.dump(decision, f)
        return decision

    p = {"out": "{{ params.out }}", "as_of": "{{ params.as_of }}", "train_end": "{{ params.train_end }}",
         "fv": "{{ params.feature_version }}", "trigger_day": "{{ params.trigger_day }}"}
    t = check_triggers(p["trigger_day"], p["as_of"], p["train_end"])
    ds_ = build_dataset(p["out"], p["as_of"], p["train_end"], p["fv"])
    decide(t) >> [ds_, skip(), wait_labels(p["out"], t)]
    m = train_candidate(p["out"], ds_)
    ev = evaluate(p["out"], p["fv"], m)
    sh = shadow(p["out"], p["fv"], m)
    ca = canary(p["out"], p["fv"], m)
    promote(p["out"], ev, sh, ca)


retrain()

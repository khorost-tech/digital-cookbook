# Airflow 3.3 (как в data-engineering/pipelines) + окружение задач обучения /opt/ml:
# numpy и scikit-learn по requirements.txt с хешами, отдельно от зависимостей Airflow.
FROM apache/airflow:3.3.2-python3.12@sha256:9df9c8be4096b9cc626bd7cb1f2b8c712eef66c59c615f8c7e6200871ca10bd1
USER root
COPY --from=ghcr.io/astral-sh/uv:0.12.5@sha256:e85be844203885286c60ffad8a858d48afb6c5a5c237ca0e67f12e74b8f174b1 /uv /usr/local/bin/uv
COPY requirements.txt /tmp/requirements.txt
RUN uv venv --python /usr/python/bin/python3.12 /opt/ml && \
    for i in 1 2 3; do uv pip install --python /opt/ml/bin/python --require-hashes -r /tmp/requirements.txt && break; sleep 5; done && \
    chown -R airflow: /opt/ml
USER airflow
ENV OMP_NUM_THREADS=1 PYTHONHASHSEED=0 AIRFLOW__CORE__LOAD_EXAMPLES=False AIRFLOW__CORE__DAGS_FOLDER=/opt/stand/dags

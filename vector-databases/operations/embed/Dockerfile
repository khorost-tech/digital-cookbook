# Вторая модель для опыта смены модели. python:3.12-slim — по дайджесту из images.json.
FROM python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1
RUN pip install --no-cache-dir torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir sentence-transformers==3.4.1 transformers==4.49.0 numpy==2.2.3
ARG MODEL=sentence-transformers/all-MiniLM-L6-v2
ARG REVISION=1110a243fdf4706b3f48f1d95db1a4f5529b4d41
ENV MODEL=$MODEL REVISION=$REVISION
RUN python -c "from sentence_transformers import SentenceTransformer as S; S('$MODEL', revision='$REVISION')"
COPY embed_b.py /embed_b.py
ENTRYPOINT ["python", "/embed_b.py"]

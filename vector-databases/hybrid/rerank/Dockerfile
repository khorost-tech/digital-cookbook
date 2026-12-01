# python:3.12-slim — по дайджесту из images.json. Компилятор — для сборки
# pytrec-eval-terrier: готового колеса под Linux arm64 нет.
FROM python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1
RUN apt-get update && apt-get install -y --no-install-recommends g++ && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir sentence-transformers==3.4.1 transformers==4.49.0 numpy==2.2.3 pytrec-eval-terrier==0.5.10
ARG MODEL=cross-encoder/ms-marco-MiniLM-L6-v2
ARG REVISION=233902d25c440f23af6f7d6e94d2946bac0bee0a
ENV MODEL=$MODEL REVISION=$REVISION
RUN python -c "from sentence_transformers import CrossEncoder as C; C('$MODEL', revision='$REVISION')"
COPY rerank.py evaluate.py /app/
WORKDIR /work

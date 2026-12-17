FROM node:22-bookworm-slim AS web
WORKDIR /src
COPY package*.json ./
RUN npm ci
COPY public public
COPY main.tsx browserOcr.ts i18n.ts Theology.tsx theology.css session.tsx Volumes.tsx volumes.css index.html style.css tsconfig.json ./
RUN npm run build
FROM python:3.12-slim-bookworm
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libstdc++6 ca-certificates && rm -rf /var/lib/apt/lists/* && useradd -m worker
COPY requirements.txt requirements-local.txt ./
RUN pip install --no-cache-dir -r requirements-local.txt
COPY download_models.py ./
RUN python download_models.py && mkdir data && chown worker data
COPY --from=web /src/dist dist
COPY samples samples
COPY api.py theology.py engine.py style_memory.py volumes.py pdf2word.py store.py test_app.py ./
USER worker
CMD ["sh","-c","uvicorn api:app --host 0.0.0.0 --port ${PORT:-8000}"]

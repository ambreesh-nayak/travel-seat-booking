FROM node:22-alpine AS frontend
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund && mkdir vendor \
 && cp node_modules/react/umd/react.production.min.js vendor/ \
 && cp node_modules/react-dom/umd/react-dom.production.min.js vendor/
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade pip==26.2 \
 && python -m pip install --no-cache-dir -r requirements.txt
COPY api.py policy.py web.py ./
COPY web/ web/
COPY --from=frontend /build/vendor/ web/vendor/
USER 65532:65532
CMD ["python","api.py"]

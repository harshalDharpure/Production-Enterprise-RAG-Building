FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY ragscale ./ragscale
RUN pip install --no-cache-dir . && useradd --create-home --uid 10001 ragscale && mkdir /data && chown ragscale:ragscale /data
USER ragscale
ENV RAGSCALE_DATA_DIR=/data PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn","ragscale.api:app","--host","0.0.0.0","--port","8000"]

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 PORT=8765 FOLIO_DATA_DIR=/data
WORKDIR /app
COPY pyproject.toml README.md ./
COPY folio ./folio
RUN pip install --no-cache-dir .
RUN mkdir -p /data
EXPOSE 8765
CMD ["folio"]

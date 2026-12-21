FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    TZ=Etc/UTC

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY docker-entrypoint.sh /usr/local/bin/

# Install the exact locked dependencies, then the app itself.
RUN pip install --no-cache-dir uv \
    && uv export --frozen --no-dev --no-emit-project --no-hashes -o /tmp/requirements.txt \
    && pip install --no-cache-dir -r /tmp/requirements.txt \
    && pip install --no-cache-dir --no-deps . \
    && pip uninstall -y uv \
    && rm /tmp/requirements.txt \
    && mkdir -p /data

# Drops to PUID:PGID (default 99:100, Unraid's nobody:users) at startup.
ENV PUID=99 PGID=100
VOLUME /data
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["mealbot"]

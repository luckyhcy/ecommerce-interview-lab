#!/bin/sh
set -eu

python - <<'PY'
import os, socket, time

def wait(host, port, name):
    for _ in range(60):
        try:
            with socket.create_connection((host, port), 2):
                print(name, "ready")
                return
        except OSError:
            time.sleep(1)
    raise SystemExit(name + " not ready")

wait(os.environ.get("DB_HOST", "mysql"), int(os.environ.get("DB_PORT", "3306")), "mysql")
wait(os.environ.get("REDIS_HOST", "redis"), int(os.environ.get("REDIS_PORT", "6379")), "redis")
wait(os.environ.get("RABBIT_HOST", "rabbitmq"), int(os.environ.get("RABBIT_PORT", "5672")), "rabbitmq")
PY

if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
  alembic upgrade head
  python -m app.seed
fi
exec "$@"

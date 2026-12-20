import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.router import router
from app.config import settings
from app.errors import BizError
from app.metrics import MetricsMiddleware, metrics_response
from app.redis_client import get_redis
from app.seed import init_and_seed
from app.services.outbox import poll_once

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("ecommerce")
_stop = threading.Event()


def _poll_loop() -> None:
    while not _stop.is_set():
        try:
            poll_once()
        except Exception:
            logger.exception("outbox poll failed")
        _stop.wait(2)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.auto_seed:
        try:
            init_and_seed()
        except Exception:
            logger.exception("seed failed")
    thread = None
    if settings.outbox_poller:
        thread = threading.Thread(target=_poll_loop, name="outbox", daemon=True)
        thread.start()
    yield
    _stop.set()
    if thread:
        thread.join(timeout=1)


app = FastAPI(title="ecommerce-interview-lab", lifespan=lifespan)
app.add_middleware(MetricsMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router, prefix="/api")


@app.exception_handler(BizError)
def handle_biz(_request: Request, exc: BizError):
    return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    from app.db import SessionLocal

    database = SessionLocal()
    try:
        database.execute(text("SELECT 1"))
        get_redis().ping()
    finally:
        database.close()
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    return metrics_response()

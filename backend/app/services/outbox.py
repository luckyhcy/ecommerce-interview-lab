import logging
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.messaging import try_publish
from app.models import Outbox
from app.redis_client import get_redis
from app.services.cart import persist_cart
from app.services.marketing import persist_seckill
from app.services.payment import compensate
from app.services.trade import close_order
from app.util import utcnow

logger = logging.getLogger("ecommerce.outbox")


def handle_message(db: Session, redis, topic: str, payload: dict) -> None:
    if topic == "order_timeout":
        close_order(db, int(payload["order_id"]), commit=False)
    elif topic == "pay_compensate":
        compensate(db, redis, str(payload["payment_no"]))
    elif topic == "seckill_persist":
        persist_seckill(db, redis, int(payload["ticket_id"]), int(payload["address_id"]))
    elif topic == "cart_persist":
        persist_cart(db, redis, int(payload["user_id"]))
    else:
        logger.warning("unknown topic %s", topic)


def _claim_and_handle(session_factory, redis, outbox_id: int) -> None:
    db = session_factory()
    try:
        now = utcnow()
        claimed = db.execute(
            update(Outbox)
            .where(Outbox.id == outbox_id, Outbox.status == "pending")
            .values(status="processing", updated_at=now)
        )
        db.commit()
        if claimed.rowcount != 1:
            return
        row = db.get(Outbox, outbox_id)
        payload = dict(row.payload or {})
        payload["outbox_id"] = outbox_id
        published = try_publish(row.topic, payload)
        if published:
            db.execute(
                update(Outbox).where(Outbox.id == outbox_id, Outbox.status == "processing").values(status="published", updated_at=utcnow())
            )
            db.commit()
            return
        handle_message(db, redis, row.topic, payload)
        db.execute(update(Outbox).where(Outbox.id == outbox_id).values(status="done", updated_at=utcnow()))
        db.commit()
    except Exception:
        logger.exception("outbox handle failed id=%s", outbox_id)
        db.rollback()
        db.execute(
            update(Outbox)
            .where(Outbox.id == outbox_id, Outbox.status == "processing")
            .values(status="pending", updated_at=utcnow())
        )
        db.commit()
    finally:
        db.close()


def consume_payload(session_factory, redis, payload: dict) -> bool:
    """Rabbit 消费者。只认 published/processing，处理函数本身幂等。"""
    outbox_id = payload.get("outbox_id")
    topic = payload.get("topic")
    if not outbox_id or not topic:
        return True
    db = session_factory()
    try:
        claimed = db.execute(
            update(Outbox)
            .where(Outbox.id == int(outbox_id), Outbox.status.in_(("published", "processing")))
            .values(status="handling", updated_at=utcnow())
        )
        db.commit()
        if claimed.rowcount != 1:
            current = db.get(Outbox, int(outbox_id))
            return current is None or current.status in ("done", "handling")
        handle_message(db, redis, topic, payload)
        db.execute(update(Outbox).where(Outbox.id == int(outbox_id)).values(status="done", updated_at=utcnow()))
        db.commit()
        return True
    except Exception:
        logger.exception("consume failed id=%s", outbox_id)
        db.rollback()
        db.execute(
            update(Outbox)
            .where(Outbox.id == int(outbox_id), Outbox.status == "handling")
            .values(status="published", updated_at=utcnow())
        )
        db.commit()
        return False
    finally:
        db.close()


def poll_once(session_factory=None, redis=None) -> int:
    session_factory = session_factory or SessionLocal
    redis = redis or get_redis()
    db = session_factory()
    try:
        now = utcnow()
        stale = now - timedelta(seconds=60)
        db.execute(
            update(Outbox)
            .where(Outbox.status.in_(("processing", "handling")), Outbox.updated_at <= stale)
            .values(status="pending", updated_at=now)
        )
        stuck = db.execute(select(Outbox.id).where(Outbox.status == "published", Outbox.updated_at <= stale)).scalars().all()
        db.commit()
        ids = db.execute(
            select(Outbox.id).where(Outbox.status == "pending", Outbox.available_at <= now).limit(20)
        ).scalars().all()
    finally:
        db.close()
    for outbox_id in stuck:
        _inline_handle(session_factory, redis, int(outbox_id), "published")
    for outbox_id in ids:
        _claim_and_handle(session_factory, redis, int(outbox_id))
    return len(ids)


def _inline_handle(session_factory, redis, outbox_id: int, from_status: str) -> None:
    """Rabbit 有消息但消费者没确认时，轮询器把同一条 Outbox 直接执行掉。"""
    db = session_factory()
    try:
        claimed = db.execute(
            update(Outbox)
            .where(Outbox.id == outbox_id, Outbox.status == from_status)
            .values(status="handling", updated_at=utcnow())
        )
        db.commit()
        if claimed.rowcount != 1:
            return
        row = db.get(Outbox, outbox_id)
        handle_message(db, redis, row.topic, dict(row.payload or {}))
        db.execute(update(Outbox).where(Outbox.id == outbox_id).values(status="done", updated_at=utcnow()))
        db.commit()
    except Exception:
        logger.exception("inline outbox failed id=%s", outbox_id)
        db.rollback()
        db.execute(
            update(Outbox).where(Outbox.id == outbox_id, Outbox.status == "handling").values(status="pending", updated_at=utcnow())
        )
        db.commit()
    finally:
        db.close()

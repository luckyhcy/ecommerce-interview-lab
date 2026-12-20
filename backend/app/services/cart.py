from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import BizError
from app.models import CartItem, Outbox, Sku, Spu
from app.util import utcnow


def _key(user_id: int) -> str:
    return f"cart:{user_id}"


def _enqueue(db: Session, user_id: int) -> None:
    db.add(Outbox(topic="cart_persist", payload={"user_id": user_id}, status="pending", available_at=utcnow()))


def _hydrate(db: Session, redis, user_id: int) -> None:
    key = _key(user_id)
    if redis.exists(key):
        return
    rows = db.execute(select(CartItem).where(CartItem.user_id == user_id)).scalars().all()
    if not rows:
        return
    redis.hset(key, mapping={str(row.sku_id): row.qty for row in rows})


def list_cart(db: Session, redis, user_id: int) -> dict:
    _hydrate(db, redis, user_id)
    raw = redis.hgetall(_key(user_id))
    items = []
    amount = 0
    for sku_s, qty_s in raw.items():
        qty = int(qty_s)
        if qty <= 0:
            continue
        sku = db.get(Sku, int(sku_s))
        if sku is None:
            continue
        spu = db.get(Spu, sku.spu_id)
        line = sku.sale_price * qty
        amount += line
        items.append(
            {
                "sku_id": sku.id,
                "spu_id": sku.spu_id,
                "title": spu.title if spu else "",
                "cover": spu.cover if spu else "",
                "qty": qty,
                "sale_price": sku.sale_price,
                "line_amount": line,
            }
        )
    return {"items": items, "goods_amount": amount}


def add_item(db: Session, redis, user_id: int, sku_id: int, qty: int) -> dict:
    sku = db.get(Sku, sku_id)
    if sku is None or sku.status != "on":
        raise BizError("not_found", "SKU 不存在", 404)
    if qty <= 0:
        raise BizError("qty", "数量不合法", 400)
    key = _key(user_id)
    _hydrate(db, redis, user_id)
    current = int(redis.hget(key, str(sku_id)) or 0)
    redis.hset(key, str(sku_id), min(current + qty, 99))
    redis.expire(key, 30 * 24 * 3600)
    _enqueue(db, user_id)
    db.commit()
    return list_cart(db, redis, user_id)


def set_qty(db: Session, redis, user_id: int, sku_id: int, qty: int) -> dict:
    key = _key(user_id)
    _hydrate(db, redis, user_id)
    if qty <= 0:
        redis.hdel(key, str(sku_id))
    else:
        redis.hset(key, str(sku_id), min(qty, 99))
    _enqueue(db, user_id)
    db.commit()
    return list_cart(db, redis, user_id)


def persist_cart(db: Session, redis, user_id: int) -> None:
    raw = redis.hgetall(_key(user_id))
    existing = db.execute(select(CartItem).where(CartItem.user_id == user_id)).scalars().all()
    by_sku = {row.sku_id: row for row in existing}
    seen: set[int] = set()
    for sku_s, qty_s in raw.items():
        sku_id = int(sku_s)
        qty = int(qty_s)
        if qty <= 0:
            continue
        seen.add(sku_id)
        if sku_id in by_sku:
            by_sku[sku_id].qty = qty
        else:
            db.add(CartItem(user_id=user_id, sku_id=sku_id, qty=qty))
    for sku_id, row in by_sku.items():
        if sku_id not in seen:
            db.delete(row)

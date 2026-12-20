import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import bloom
from app.config import settings
from app.errors import BizError
from app.models import Category, CategoryAttribute, Inventory, Sku, SkuAttributeValue, Spu

# 不存在的商品短 TTL，挡住穿透。过期时间按 spu_id 错开，避免整批详情同一秒失效（雪崩）。
_MISSING_TTL = 15


def list_categories(db: Session) -> list[dict]:
    rows = db.execute(select(Category).order_by(Category.sort, Category.id)).scalars().all()
    return [{"id": row.id, "parent_id": row.parent_id, "name": row.name, "sort": row.sort} for row in rows]


def list_products(db: Session, category_id: int | None, q: str | None, page: int, page_size: int) -> dict:
    stmt = select(Spu).where(Spu.status == "on")
    if category_id:
        stmt = stmt.where(Spu.category_id == category_id)
    if q:
        stmt = stmt.where(Spu.title.contains(q))
    stmt = stmt.order_by(Spu.id.desc())
    spus = db.execute(stmt.offset((page - 1) * page_size).limit(page_size)).scalars().all()
    if not spus:
        return {"items": [], "page": page, "page_size": page_size}
    spu_ids = [spu.id for spu in spus]
    skus = db.execute(select(Sku).where(Sku.spu_id.in_(spu_ids), Sku.status == "on")).scalars().all()
    price_by_spu: dict[int, list[Sku]] = {}
    for sku in skus:
        price_by_spu.setdefault(sku.spu_id, []).append(sku)
    items = []
    for spu in spus:
        group = price_by_spu.get(spu.id) or []
        min_price = min((sku.sale_price for sku in group), default=0)
        market = min((sku.market_price for sku in group), default=0)
        items.append(
            {
                "id": spu.id,
                "title": spu.title,
                "subtitle": spu.subtitle,
                "cover": spu.cover,
                "category_id": spu.category_id,
                "min_price": min_price,
                "market_price": market,
            }
        )
    return {"items": items, "page": page, "page_size": page_size}


def _specs_for_skus(db: Session, sku_ids: list[int]) -> dict[int, dict[str, str]]:
    if not sku_ids:
        return {}
    rows = db.execute(
        select(SkuAttributeValue.sku_id, CategoryAttribute.name, SkuAttributeValue.value)
        .join(CategoryAttribute, CategoryAttribute.id == SkuAttributeValue.attribute_id)
        .where(SkuAttributeValue.sku_id.in_(sku_ids))
    ).all()
    specs: dict[int, dict[str, str]] = {}
    for sku_id, name, value in rows:
        specs.setdefault(sku_id, {})[name] = value
    return specs


def build_detail(db: Session, spu_id: int) -> dict:
    spu = db.get(Spu, spu_id)
    if spu is None or spu.status != "on":
        raise BizError("not_found", "商品不存在", 404)
    attrs = db.execute(
        select(CategoryAttribute).where(CategoryAttribute.category_id == spu.category_id).order_by(CategoryAttribute.sort)
    ).scalars().all()
    skus = db.execute(select(Sku).where(Sku.spu_id == spu.id, Sku.status == "on").order_by(Sku.id)).scalars().all()
    sku_ids = [sku.id for sku in skus]
    specs = _specs_for_skus(db, sku_ids)
    inventories = db.execute(select(Inventory).where(Inventory.sku_id.in_(sku_ids))).scalars().all() if sku_ids else []
    stock_map = {row.sku_id: row.available for row in inventories}
    values_by_attr: dict[str, list[str]] = {attr.name: [] for attr in attrs}
    for sku_id in sku_ids:
        for name, value in specs.get(sku_id, {}).items():
            bucket = values_by_attr.setdefault(name, [])
            if value not in bucket:
                bucket.append(value)
    return {
        "id": spu.id,
        "title": spu.title,
        "subtitle": spu.subtitle,
        "cover": spu.cover,
        "detail": spu.detail,
        "category_id": spu.category_id,
        "attributes": [{"id": attr.id, "name": attr.name, "values": values_by_attr.get(attr.name, [])} for attr in attrs],
        "skus": [
            {
                "id": sku.id,
                "sku_code": sku.sku_code,
                "sale_price": sku.sale_price,
                "market_price": sku.market_price,
                "stock": stock_map.get(sku.id, 0),
                "specs": specs.get(sku.id, {}),
            }
            for sku in skus
        ],
    }


def _detail_ttl(spu_id: int) -> int:
    return settings.product_cache_ttl + (spu_id % 15)


def _read_detail_cache(redis, key: str) -> dict | None:
    cached = redis.get(key)
    if not cached:
        return None
    data = json.loads(cached)
    if data.get("_missing"):
        raise BizError("not_found", "商品不存在", 404)
    return data


def get_detail(db: Session, redis, spu_id: int) -> dict:
    key = f"product:detail:{spu_id}"
    cached = _read_detail_cache(redis, key)
    if cached is not None:
        return cached
    # 布隆过滤器已预热且判定不存在：不再打 MySQL。
    if bloom.is_ready(redis) and not bloom.might_contain(redis, spu_id):
        redis.setex(key, _MISSING_TTL, json.dumps({"_missing": True}))
        raise BizError("not_found", "商品不存在", 404)

    lock_key = f"product:detail:lock:{spu_id}"
    got_lock = bool(redis.set(lock_key, "1", nx=True, ex=5))
    if not got_lock:
        cached = _read_detail_cache(redis, key)
        if cached is not None:
            return cached
    try:
        try:
            data = build_detail(db, spu_id)
        except BizError as exc:
            if exc.code == "not_found":
                redis.setex(key, _MISSING_TTL, json.dumps({"_missing": True}))
            raise
        bloom.add(redis, spu_id)
        redis.setex(key, _detail_ttl(spu_id), json.dumps(data, ensure_ascii=False))
        return data
    finally:
        if got_lock:
            redis.delete(lock_key)


def bust_detail(redis, spu_id: int) -> None:
    redis.delete(f"product:detail:{spu_id}")


def update_sku_price(db: Session, redis, sku_id: int, sale_price: int) -> dict:
    sku = db.get(Sku, sku_id)
    if sku is None:
        raise BizError("not_found", "SKU 不存在", 404)
    sku.sale_price = sale_price
    db.commit()
    bust_detail(redis, sku.spu_id)
    return {"id": sku.id, "spu_id": sku.spu_id, "sale_price": sku.sale_price}

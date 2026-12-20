import json
import secrets

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.errors import BizError
from app.metrics import note_checkout
from app.models import (
    Address,
    CategoryAttribute,
    CouponTemplate,
    Order,
    OrderItem,
    Outbox,
    Payment,
    Promotion,
    SeckillActivity,
    Sku,
    SkuAttributeValue,
    Spu,
    User,
    UserCoupon,
    AfterSale,
)
from app.pricing import build_quote
from app.services.inventory import lock_stock, release_lock
from app.state_machine import transit
from app.util import after, new_no, utcnow


def _spec(db: Session, sku_id: int) -> str:
    rows = db.execute(
        select(CategoryAttribute.name, SkuAttributeValue.value)
        .join(CategoryAttribute, CategoryAttribute.id == SkuAttributeValue.attribute_id)
        .where(SkuAttributeValue.sku_id == sku_id)
    ).all()
    return " / ".join(f"{name}:{value}" for name, value in rows)


def load_items(db: Session, raw_items: list[dict]) -> list[dict]:
    merged: dict[int, int] = {}
    for item in raw_items:
        sku_id = int(item["sku_id"])
        qty = int(item["qty"])
        if qty <= 0:
            raise BizError("qty", "数量不合法", 400)
        merged[sku_id] = merged.get(sku_id, 0) + qty
    loaded = []
    for sku_id, qty in merged.items():
        sku = db.get(Sku, sku_id)
        if sku is None or sku.status != "on":
            raise BizError("not_found", "SKU 不存在", 404)
        spu = db.get(Spu, sku.spu_id)
        if spu is None or spu.status != "on":
            raise BizError("not_found", "商品已下架", 404)
        loaded.append(
            {
                "sku_id": sku.id,
                "qty": qty,
                "sale_price": sku.sale_price,
                "title": spu.title,
                "spec": _spec(db, sku.id),
            }
        )
    if not loaded:
        raise BizError("empty", "没有商品", 400)
    return loaded


def active_promotions(db: Session) -> tuple[dict[int, int], list[dict]]:
    now = utcnow()
    rows = db.execute(
        select(Promotion).where(Promotion.status == "on", Promotion.start_at <= now, Promotion.end_at >= now)
    ).scalars().all()
    limited: dict[int, int] = {}
    full_rules: list[dict] = []
    for row in rows:
        if row.type == "limited_discount":
            for sku_s, price in (row.config or {}).get("sku_prices", {}).items():
                limited[int(sku_s)] = int(price)
        elif row.type == "full_reduction":
            full_rules.append({"threshold": int(row.config["threshold"]), "reduction": int(row.config["reduction"])})
    return limited, full_rules


def _coupon_dict(db: Session, user_id: int, user_coupon_id: int | None) -> dict | None:
    if not user_coupon_id:
        return None
    coupon = db.get(UserCoupon, user_coupon_id)
    if coupon is None or coupon.user_id != user_id or coupon.status != "unused":
        raise BizError("coupon", "优惠券不可用", 400)
    template = db.get(CouponTemplate, coupon.template_id)
    now = utcnow()
    if template is None or template.status != "on" or not (template.start_at <= now <= template.end_at):
        raise BizError("coupon", "优惠券不在有效期", 400)
    return {"id": coupon.id, "threshold": template.threshold, "discount": template.discount, "name": template.name}


def list_my_coupons(db: Session, user_id: int) -> list[dict]:
    rows = db.execute(
        select(UserCoupon, CouponTemplate)
        .join(CouponTemplate, CouponTemplate.id == UserCoupon.template_id)
        .where(UserCoupon.user_id == user_id)
        .order_by(UserCoupon.id.desc())
    ).all()
    return [
        {
            "id": coupon.id,
            "name": template.name,
            "threshold": template.threshold,
            "discount": template.discount,
            "status": coupon.status,
        }
        for coupon, template in rows
    ]


def _forced_prices(db: Session, scene: str, activity_id: int | None, loaded: list[dict]) -> dict[int, int] | None:
    if scene == "normal":
        return None
    if scene == "seckill":
        activity = db.get(SeckillActivity, activity_id)
        if activity is None:
            raise BizError("activity", "秒杀活动不存在", 404)
        if len(loaded) != 1 or loaded[0]["sku_id"] != activity.sku_id or loaded[0]["qty"] != 1:
            raise BizError("seckill_item", "秒杀只支持活动 SKU 一件", 400)
        return {activity.sku_id: activity.seckill_price}
    if scene == "group":
        from app.models import GroupActivity

        activity = db.get(GroupActivity, activity_id)
        if activity is None:
            raise BizError("activity", "拼团活动不存在", 404)
        if any(item["sku_id"] != activity.sku_id for item in loaded):
            raise BizError("group_item", "拼团商品不匹配", 400)
        return {activity.sku_id: activity.group_price}
    raise BizError("scene", "不支持的下单场景", 400)


def quote_for(
    db: Session,
    user: User,
    raw_items: list[dict],
    user_coupon_id: int | None,
    scene: str = "normal",
    activity_id: int | None = None,
):
    loaded = load_items(db, raw_items)
    forced = _forced_prices(db, scene, activity_id, loaded)
    limited: dict[int, int] = {}
    full_rules: list[dict] = []
    coupon = None
    if forced is None:
        limited, full_rules = active_promotions(db)
        coupon = _coupon_dict(db, user.id, user_coupon_id)
    quote = build_quote(loaded, forced_prices=forced, limited_prices=limited, full_rules=full_rules, coupon=coupon)
    return loaded, quote, coupon


def preview(db: Session, redis, user: User, raw_items: list[dict], user_coupon_id: int | None) -> dict:
    _loaded, quote, coupon = quote_for(db, user, raw_items, user_coupon_id)
    token = secrets.token_urlsafe(16)
    payload = quote.to_dict()
    payload["user_coupon_id"] = coupon["id"] if coupon and quote.coupon_off else None
    payload["item_key"] = [[line.sku_id, line.qty] for line in quote.lines]
    redis.setex(f"quote:{user.id}:{token}", 600, json.dumps(payload, ensure_ascii=False))
    payload["token"] = token
    payload["coupons"] = list_my_coupons(db, user.id)
    return payload


def _load_quote(redis, user_id: int, token: str, raw_items: list[dict]) -> dict:
    raw = redis.get(f"quote:{user_id}:{token}")
    if not raw:
        raise BizError("quote", "结算已过期，请重新确认", 400)
    saved = json.loads(raw)
    requested_map: dict[int, int] = {}
    for item in raw_items:
        sku_id = int(item["sku_id"])
        requested_map[sku_id] = requested_map.get(sku_id, 0) + int(item["qty"])
    requested = sorted(requested_map.items())
    stored = sorted((int(sku_id), int(qty)) for sku_id, qty in saved["item_key"])
    if requested != stored:
        raise BizError("quote", "商品已变化，请重新结算", 409)
    return saved


def _address_snapshot(address: Address) -> dict:
    return {
        "name": address.name,
        "phone": address.phone,
        "province": address.province,
        "city": address.city,
        "district": address.district,
        "detail": address.detail,
    }


def create_order(
    db: Session,
    *,
    user: User,
    address: Address,
    items: list[dict],
    idempotency_key: str,
    scene: str = "normal",
    activity_id: int | None = None,
    user_coupon_id: int | None = None,
    quote_pay_amount: int | None = None,
    commit: bool = True,
) -> tuple[Order, bool]:
    if not idempotency_key:
        raise BizError("idempotency", "缺少 Idempotency-Key", 400)
    if address.user_id != user.id:
        raise BizError("address", "地址不存在", 404)
    existing = db.execute(
        select(Order).where(Order.user_id == user.id, Order.idempotency_key == idempotency_key)
    ).scalar_one_or_none()
    if existing:
        return existing, False

    _loaded, quote, coupon = quote_for(db, user, items, user_coupon_id, scene, activity_id)
    if quote_pay_amount is not None and quote.pay_amount != int(quote_pay_amount):
        raise BizError("price_changed", "价格已变化，请重新结算", 409)
    transit("created", "pending_pay")
    for line in quote.lines:
        lock_stock(db, line.sku_id, line.qty)
    order = Order(
        order_no=new_no("O"),
        user_id=user.id,
        status="pending_pay",
        goods_amount=quote.goods_amount,
        discount_amount=quote.activity_off + quote.limited_off + quote.full_off + quote.coupon_off,
        pay_amount=quote.pay_amount,
        address_snapshot=_address_snapshot(address),
        price_snapshot=quote.to_dict(),
        idempotency_key=idempotency_key,
        scene=scene,
        activity_id=activity_id,
        user_coupon_id=coupon["id"] if coupon and quote.coupon_off else None,
    )
    db.add(order)
    db.flush()
    for line in quote.lines:
        db.add(
            OrderItem(
                order_id=order.id,
                sku_id=line.sku_id,
                title=line.title,
                spec=line.spec,
                unit_price=line.unit_price,
                qty=line.qty,
                line_amount=line.line_amount,
            )
        )
    if order.user_coupon_id:
        row = db.get(UserCoupon, order.user_coupon_id)
        row.status = "used"
        row.order_id = order.id
    db.add(
        Outbox(
            topic="order_timeout",
            payload={"order_id": order.id},
            status="pending",
            available_at=after(settings.order_timeout_seconds),
        )
    )
    if not commit:
        db.flush()
        return order, True
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.execute(
            select(Order).where(Order.user_id == user.id, Order.idempotency_key == idempotency_key)
        ).scalar_one_or_none()
        if existing:
            return existing, False
        raise
    db.refresh(order)
    note_checkout()
    return order, True


def create_from_quote(
    db: Session,
    redis,
    user: User,
    address_id: int,
    raw_items: list[dict],
    user_coupon_id: int | None,
    quote_token: str,
    idempotency_key: str,
) -> tuple[Order, bool]:
    address = db.get(Address, address_id)
    if address is None or address.user_id != user.id:
        raise BizError("address", "地址不存在", 404)
    saved = _load_quote(redis, user.id, quote_token, raw_items)
    return create_order(
        db,
        user=user,
        address=address,
        items=raw_items,
        idempotency_key=idempotency_key,
        user_coupon_id=saved.get("user_coupon_id") or user_coupon_id,
        quote_pay_amount=saved["pay_amount"],
        commit=True,
    )


def _items(db: Session, order_id: int) -> list[OrderItem]:
    return db.execute(select(OrderItem).where(OrderItem.order_id == order_id)).scalars().all()


def serialize_order(db: Session, order: Order) -> dict:
    items = _items(db, order.id)
    payment = db.execute(select(Payment).where(Payment.order_id == order.id).order_by(Payment.id.desc())).scalars().first()
    aftersale = db.execute(select(AfterSale).where(AfterSale.order_id == order.id).order_by(AfterSale.id.desc())).scalars().first()
    return {
        "order_no": order.order_no,
        "status": order.status,
        "scene": order.scene,
        "goods_amount": order.goods_amount,
        "discount_amount": order.discount_amount,
        "pay_amount": order.pay_amount,
        "address": order.address_snapshot,
        "price_snapshot": order.price_snapshot,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "paid_at": order.paid_at.isoformat() if order.paid_at else None,
        "items": [
            {
                "sku_id": item.sku_id,
                "title": item.title,
                "spec": item.spec,
                "unit_price": item.unit_price,
                "qty": item.qty,
                "line_amount": item.line_amount,
            }
            for item in items
        ],
        "payment_no": payment.payment_no if payment else None,
        "payment_status": payment.status if payment else None,
        "aftersale": (
            {"aftersale_no": aftersale.aftersale_no, "status": aftersale.status, "id": aftersale.id, "reason": aftersale.reason}
            if aftersale
            else None
        ),
    }


def get_user_order(db: Session, user_id: int, order_no: str) -> Order:
    order = db.execute(select(Order).where(Order.order_no == order_no)).scalar_one_or_none()
    if order is None or order.user_id != user_id:
        raise BizError("not_found", "订单不存在", 404)
    return order


def list_orders(db: Session, user_id: int) -> list[dict]:
    rows = db.execute(select(Order).where(Order.user_id == user_id).order_by(Order.id.desc())).scalars().all()
    return [serialize_order(db, row) for row in rows]


def _release_coupon(db: Session, order: Order) -> None:
    if not order.user_coupon_id:
        return
    coupon = db.get(UserCoupon, order.user_coupon_id)
    if coupon and coupon.order_id == order.id and coupon.status == "used":
        coupon.status = "unused"
        coupon.order_id = None


def close_order(db: Session, order_id: int, commit: bool = True) -> bool:
    order = db.get(Order, order_id)
    if order is None or order.status != "pending_pay":
        return False
    transit(order.status, "closed")
    result = db.execute(
        update(Order)
        .where(Order.id == order.id, Order.status == "pending_pay")
        .values(status="closed", closed_at=utcnow())
    )
    if result.rowcount != 1:
        return False
    order.status = "closed"
    for item in _items(db, order.id):
        release_lock(db, item.sku_id, item.qty)
    _release_coupon(db, order)
    if commit:
        db.commit()
    return True


def cancel_order(db: Session, user: User, order_no: str) -> dict:
    order = get_user_order(db, user.id, order_no)
    if order.status != "pending_pay":
        raise BizError("status", "只有待支付订单可以取消", 409)
    close_order(db, order.id, commit=True)
    db.refresh(order)
    return serialize_order(db, order)


def cas_order(db: Session, order: Order, src: str, dst: str, **extra) -> None:
    transit(src, dst)
    result = db.execute(update(Order).where(Order.id == order.id, Order.status == src).values(status=dst, **extra))
    if result.rowcount != 1:
        raise BizError("conflict", "订单状态已变化", 409)
    order.status = dst
    for key, value in extra.items():
        setattr(order, key, value)


def ship_order(db: Session, order_no: str) -> dict:
    order = db.execute(select(Order).where(Order.order_no == order_no)).scalar_one_or_none()
    if order is None:
        raise BizError("not_found", "订单不存在", 404)
    cas_order(db, order, "paid", "fulfilling")
    db.commit()
    return serialize_order(db, order)


def confirm_order(db: Session, user: User, order_no: str) -> dict:
    order = get_user_order(db, user.id, order_no)
    cas_order(db, order, "fulfilling", "completed")
    db.commit()
    return serialize_order(db, order)

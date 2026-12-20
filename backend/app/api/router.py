from fastapi import APIRouter, Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import BizError
from app.models import Order, Payment, Promotion
from app.redis_client import get_redis
from app.schemas import (
    AddressIn,
    AfterSaleIn,
    BindIn,
    CartIn,
    CartQtyIn,
    CreateOrderIn,
    GroupOpenIn,
    LoginIn,
    MockPayIn,
    NotifyIn,
    PhoneIn,
    PrepayIn,
    PreviewIn,
    RefundNotifyIn,
    SeckillRushIn,
    SkuPriceIn,
    SubscriptionIn,
)
from app.services import auth as auth_service
from app.services import cart as cart_service
from app.services import catalog as catalog_service
from app.services import marketing as marketing_service
from app.services import payment as payment_service
from app.services import trade as trade_service
from app.services.auth import current_user, require_admin

router = APIRouter()


def user_dep(authorization: str | None = Header(default=None), db: Session = Depends(get_db), redis=Depends(get_redis)):
    return current_user(db, redis, authorization)


def admin_dep(x_admin_token: str = Header(default="", alias="X-Admin-Token")):
    require_admin(x_admin_token)


def idem_key(idempotency_key: str = Header(alias="Idempotency-Key")) -> str:
    if not idempotency_key.strip():
        raise BizError("idempotency", "缺少 Idempotency-Key", 400)
    return idempotency_key.strip()


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db), redis=Depends(get_redis)):
    return auth_service.login(db, redis, body.code)


@router.get("/me")
def me(user=Depends(user_dep)):
    return {
        "id": user.id,
        "openid": user.openid,
        "nickname": user.nickname,
        "phone": user.phone,
        "avatar": user.avatar,
        "invite_code": user.invite_code,
        "inviter_id": user.inviter_id,
    }


@router.post("/auth/phone")
def phone(body: PhoneIn, user=Depends(user_dep), db: Session = Depends(get_db)):
    return auth_service.bind_phone(db, user, body.phone_code)


@router.get("/addresses")
def addresses(user=Depends(user_dep), db: Session = Depends(get_db)):
    return auth_service.list_addresses(db, user.id)


@router.post("/addresses")
def create_address(body: AddressIn, user=Depends(user_dep), db: Session = Depends(get_db)):
    return auth_service.save_address(db, user.id, body.model_dump())


@router.put("/addresses/{address_id}")
def update_address(address_id: int, body: AddressIn, user=Depends(user_dep), db: Session = Depends(get_db)):
    return auth_service.save_address(db, user.id, body.model_dump(), address_id)


@router.delete("/addresses/{address_id}")
def remove_address(address_id: int, user=Depends(user_dep), db: Session = Depends(get_db)):
    auth_service.delete_address(db, user.id, address_id)
    return {"ok": True}


@router.post("/me/subscriptions")
def subscribe(body: SubscriptionIn, user=Depends(user_dep), db: Session = Depends(get_db)):
    return auth_service.log_subscription(db, user.id, body.template_id, body.status)


@router.get("/categories")
def categories(db: Session = Depends(get_db)):
    return catalog_service.list_categories(db)


@router.get("/products")
def products(category_id: int | None = None, q: str | None = None, page: int = 1, page_size: int = 20, db: Session = Depends(get_db)):
    return catalog_service.list_products(db, category_id, q, max(page, 1), min(page_size, 50))


@router.get("/products/{spu_id}")
def product_detail(spu_id: int, db: Session = Depends(get_db), redis=Depends(get_redis)):
    return catalog_service.get_detail(db, redis, spu_id)


@router.patch("/admin/skus/{sku_id}")
def admin_price(sku_id: int, body: SkuPriceIn, db: Session = Depends(get_db), redis=Depends(get_redis), _: None = Depends(admin_dep)):
    return catalog_service.update_sku_price(db, redis, sku_id, body.sale_price)


@router.get("/cart")
def cart(user=Depends(user_dep), db: Session = Depends(get_db), redis=Depends(get_redis)):
    return cart_service.list_cart(db, redis, user.id)


@router.post("/cart/items")
def add_cart(body: CartIn, user=Depends(user_dep), db: Session = Depends(get_db), redis=Depends(get_redis)):
    return cart_service.add_item(db, redis, user.id, body.sku_id, body.qty)


@router.patch("/cart/items/{sku_id}")
def patch_cart(sku_id: int, body: CartQtyIn, user=Depends(user_dep), db: Session = Depends(get_db), redis=Depends(get_redis)):
    return cart_service.set_qty(db, redis, user.id, sku_id, body.qty)


@router.delete("/cart/items/{sku_id}")
def delete_cart(sku_id: int, user=Depends(user_dep), db: Session = Depends(get_db), redis=Depends(get_redis)):
    return cart_service.set_qty(db, redis, user.id, sku_id, 0)


@router.post("/checkout/preview")
def preview(body: PreviewIn, user=Depends(user_dep), db: Session = Depends(get_db), redis=Depends(get_redis)):
    return trade_service.preview(db, redis, user, [item.model_dump() for item in body.items], body.user_coupon_id)


@router.post("/orders")
def create_order(
    body: CreateOrderIn,
    user=Depends(user_dep),
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
    key: str = Depends(idem_key),
):
    order, _created = trade_service.create_from_quote(
        db, redis, user, body.address_id, [item.model_dump() for item in body.items], body.user_coupon_id, body.quote_token, key
    )
    return trade_service.serialize_order(db, order)


@router.get("/orders")
def orders(user=Depends(user_dep), db: Session = Depends(get_db)):
    return trade_service.list_orders(db, user.id)


@router.get("/orders/{order_no}")
def order_detail(order_no: str, user=Depends(user_dep), db: Session = Depends(get_db)):
    return payment_service.order_view(db, user, order_no)


@router.post("/orders/{order_no}/cancel")
def cancel(order_no: str, user=Depends(user_dep), db: Session = Depends(get_db)):
    return trade_service.cancel_order(db, user, order_no)


@router.post("/orders/{order_no}/confirm")
def confirm(order_no: str, user=Depends(user_dep), db: Session = Depends(get_db)):
    return trade_service.confirm_order(db, user, order_no)


@router.post("/admin/orders/{order_no}/ship")
def ship(order_no: str, db: Session = Depends(get_db), _: None = Depends(admin_dep)):
    return trade_service.ship_order(db, order_no)


@router.post("/payments/prepay")
def prepay(body: PrepayIn, user=Depends(user_dep), db: Session = Depends(get_db), redis=Depends(get_redis)):
    return payment_service.prepay(db, redis, user, body.order_no)


@router.post("/payments/notify")
def notify(body: NotifyIn, db: Session = Depends(get_db)):
    return payment_service.apply_notify(db, body.model_dump())


@router.post("/payments/mock/confirm")
def mock_pay(body: MockPayIn, user=Depends(user_dep), db: Session = Depends(get_db), redis=Depends(get_redis)):
    return payment_service.mock_confirm(db, redis, user, body.payment_no, body.mode)


@router.post("/payments/{payment_no}/sync")
def sync_payment(payment_no: str, user=Depends(user_dep), db: Session = Depends(get_db), redis=Depends(get_redis)):
    payment = db.execute(select(Payment).where(Payment.payment_no == payment_no)).scalar_one_or_none()
    if payment is None:
        raise BizError("not_found", "支付单不存在", 404)
    order = db.get(Order, payment.order_id)
    if order is None or order.user_id != user.id:
        raise BizError("not_found", "支付单不存在", 404)
    return payment_service.compensate(db, redis, payment_no)


@router.get("/payments/reconcile")
def reconcile(date: str, db: Session = Depends(get_db), _: None = Depends(admin_dep)):
    return payment_service.reconcile(db, date)


@router.post("/aftersales")
def aftersale(body: AfterSaleIn, user=Depends(user_dep), db: Session = Depends(get_db)):
    return payment_service.create_aftersale(db, user, body.order_no, body.reason)


@router.post("/admin/aftersales/{aftersale_id}/approve")
def approve(aftersale_id: int, db: Session = Depends(get_db), redis=Depends(get_redis), _: None = Depends(admin_dep)):
    return payment_service.approve_aftersale(db, redis, aftersale_id)


@router.post("/admin/aftersales/{aftersale_id}/reject")
def reject(aftersale_id: int, db: Session = Depends(get_db), _: None = Depends(admin_dep)):
    return payment_service.reject_aftersale(db, aftersale_id)


@router.post("/payments/refund-notify")
def refund_notify(body: RefundNotifyIn, db: Session = Depends(get_db)):
    return payment_service.apply_refund_notify(db, body.model_dump())


@router.post("/aftersales/{aftersale_id}/mock-refund")
def mock_refund(aftersale_id: int, user=Depends(user_dep), db: Session = Depends(get_db), redis=Depends(get_redis)):
    return payment_service.mock_refund(db, redis, user, aftersale_id)


@router.get("/coupons")
def coupons(user=Depends(user_dep), db: Session = Depends(get_db)):
    return {"templates": marketing_service.list_templates(db), "mine": trade_service.list_my_coupons(db, user.id)}


@router.post("/coupons/{template_id}/claim")
def claim(template_id: int, user=Depends(user_dep), db: Session = Depends(get_db)):
    return marketing_service.claim_coupon(db, user, template_id)


@router.get("/promotions")
def promotions(db: Session = Depends(get_db)):
    rows = db.execute(select(Promotion).where(Promotion.status == "on")).scalars().all()
    return [
        {
            "id": row.id,
            "type": row.type,
            "name": row.name,
            "config": row.config,
            "start_at": row.start_at.isoformat(),
            "end_at": row.end_at.isoformat(),
        }
        for row in rows
    ]


@router.get("/seckill/activities")
def seckill_list(db: Session = Depends(get_db)):
    return marketing_service.list_seckill(db)


@router.post("/seckill/{activity_id}/warm")
def seckill_warm(activity_id: int, db: Session = Depends(get_db), redis=Depends(get_redis), _: None = Depends(admin_dep)):
    return marketing_service.warm_activity(db, redis, activity_id)


@router.post("/seckill/{activity_id}/rush")
def seckill_rush(activity_id: int, body: SeckillRushIn, user=Depends(user_dep), db: Session = Depends(get_db), redis=Depends(get_redis)):
    return marketing_service.rush(db, redis, user, activity_id, body.address_id)


@router.get("/seckill/tickets/{ticket_id}")
def seckill_ticket(ticket_id: int, user=Depends(user_dep), db: Session = Depends(get_db)):
    return marketing_service.get_ticket(db, user, ticket_id)


@router.get("/group-activities")
def groups(db: Session = Depends(get_db)):
    return marketing_service.list_groups(db)


@router.get("/group-activities/{activity_id}/orders")
def group_orders(activity_id: int, db: Session = Depends(get_db)):
    return marketing_service.list_open_groups(db, activity_id)


@router.post("/group-activities/{activity_id}/open")
def group_open(
    activity_id: int,
    body: GroupOpenIn,
    user=Depends(user_dep),
    db: Session = Depends(get_db),
    key: str = Depends(idem_key),
):
    return marketing_service.open_group(db, user, activity_id, body.address_id, key)


@router.post("/group-orders/{group_id}/join")
def group_join(
    group_id: int,
    body: GroupOpenIn,
    user=Depends(user_dep),
    db: Session = Depends(get_db),
    key: str = Depends(idem_key),
):
    return marketing_service.join_group(db, user, group_id, body.address_id, key)


@router.post("/distribution/bind")
def bind(body: BindIn, user=Depends(user_dep), db: Session = Depends(get_db)):
    return marketing_service.bind_inviter(db, user, body.invite_code)

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import gateway
from app.config import settings
from app.errors import BizError
from app.metrics import note_paid, note_prepay
from app.models import AfterSale, Commission, GroupActivity, GroupMember, GroupOrder, Order, OrderItem, Outbox, Payment, PaymentNotifyLog, Refund, User
from app.services.inventory import commit_sold, restock_sold
from app.services.trade import cas_order, get_user_order, serialize_order
from app.state_machine import transit
from app.util import after, new_no, utcnow


def _order_items(db: Session, order_id: int) -> list[OrderItem]:
    return db.execute(select(OrderItem).where(OrderItem.order_id == order_id)).scalars().all()


def _payment_for_order(db: Session, order_id: int) -> Payment | None:
    return db.execute(select(Payment).where(Payment.order_id == order_id).order_by(Payment.id.desc())).scalars().first()


def prepay(db: Session, redis, user: User, order_no: str) -> dict:
    order = get_user_order(db, user.id, order_no)
    if order.status != "pending_pay":
        raise BizError("status", "订单不可支付", 409)
    payment = _payment_for_order(db, order.id)
    if payment and payment.status == "success":
        raise BizError("paid", "订单已支付", 409)
    created = False
    if payment is None:
        payment = Payment(payment_no=new_no("P"), order_id=order.id, amount=order.pay_amount, status="created", channel="wx_jsapi")
        db.add(payment)
        db.flush()
        db.add(
            Outbox(
                topic="pay_compensate",
                payload={"payment_no": payment.payment_no},
                status="pending",
                available_at=after(settings.pay_compensate_seconds),
            )
        )
        created = True
    result = gateway.prepay(redis, payment.payment_no, payment.amount, user.openid)
    payment.prepay_id = result["prepay_id"]
    payment.status = "prepay"
    db.commit()
    if created:
        note_prepay()
    return {
        "payment_no": payment.payment_no,
        "order_no": order.order_no,
        "amount": payment.amount,
        "pay_params": result["pay_params"],
    }


def _write_log(db: Session, payload: dict, **fields) -> None:
    db.add(
        PaymentNotifyLog(
            payment_no=str(payload.get("payment_no") or payload.get("refund_no") or ""),
            transaction_id=str(payload.get("transaction_id") or payload.get("channel_refund_id") or ""),
            amount=int(payload.get("amount") or 0) if str(payload.get("amount") or "").lstrip("-").isdigit() else 0,
            raw=dict(payload),
            **fields,
        )
    )


def _on_paid(db: Session, order: Order) -> None:
    for item in _order_items(db, order.id):
        commit_sold(db, item.sku_id, item.qty)
    buyer = db.get(User, order.user_id)
    if buyer and buyer.inviter_id:
        amount = order.pay_amount * settings.commission_rate_bp // 10000
        exists = db.execute(select(Commission).where(Commission.order_id == order.id)).scalar_one_or_none()
        if amount > 0 and exists is None:
            db.add(
                Commission(
                    order_id=order.id,
                    inviter_id=buyer.inviter_id,
                    user_id=buyer.id,
                    amount=amount,
                    status="pending",
                )
            )
    if order.scene == "group":
        member = db.execute(select(GroupMember).where(GroupMember.order_id == order.id)).scalar_one_or_none()
        if member:
            group = db.get(GroupOrder, member.group_order_id)
            activity = db.get(GroupActivity, group.activity_id)
            group.current_size += 1
            if activity and group.current_size >= activity.group_size:
                group.status = "success"


def apply_notify(db: Session, payload: dict) -> dict:
    """回调四步：验签 → 核对金额 → 按支付单号去重 → 条件更新。任一步失败都不改订单。"""
    try:
        amount = int(payload.get("amount"))
    except (TypeError, ValueError):
        amount = -1
    txn = str(payload.get("transaction_id") or "")
    payment_no = str(payload.get("payment_no") or "")

    if not gateway.verify_params(payload):
        _write_log(db, payload, verify_ok=0, amount_ok=0, duplicate=0, result="bad_sign")
        db.commit()
        return {"result": "bad_sign"}

    payment = db.execute(select(Payment).where(Payment.payment_no == payment_no)).scalar_one_or_none()
    if payment is None:
        _write_log(db, payload, verify_ok=1, amount_ok=0, duplicate=0, result="not_found")
        db.commit()
        return {"result": "not_found"}
    if amount != payment.amount:
        _write_log(db, payload, verify_ok=1, amount_ok=0, duplicate=0, result="amount_mismatch")
        db.commit()
        return {"result": "amount_mismatch"}
    if payment.status == "success":
        _write_log(db, payload, verify_ok=1, amount_ok=1, duplicate=1, result="duplicate")
        db.commit()
        return {"result": "duplicate"}

    try:
        result = db.execute(
            update(Payment)
            .where(Payment.id == payment.id, Payment.status.in_(("created", "prepay")))
            .values(status="success", transaction_id=txn, paid_at=utcnow())
        )
        if result.rowcount != 1:
            _write_log(db, payload, verify_ok=1, amount_ok=1, duplicate=1, result="duplicate")
            db.commit()
            return {"result": "duplicate"}
        order = db.get(Order, payment.order_id)
        paid = db.execute(
            update(Order).where(Order.id == order.id, Order.status == "pending_pay").values(status="paid", paid_at=utcnow())
        )
        if paid.rowcount != 1:
            _write_log(db, payload, verify_ok=1, amount_ok=1, duplicate=0, result="need_refund")
            db.commit()
            return {"result": "need_refund"}
        transit("pending_pay", "paid")
        order.status = "paid"
        order.paid_at = utcnow()
        payment.status = "success"
        payment.transaction_id = txn
        _on_paid(db, order)
        _write_log(db, payload, verify_ok=1, amount_ok=1, duplicate=0, result="success")
        note_paid()
        db.commit()
        return {"result": "success"}
    except IntegrityError:
        db.rollback()
        _write_log(db, payload, verify_ok=1, amount_ok=1, duplicate=1, result="duplicate")
        db.commit()
        return {"result": "duplicate"}


def compensate(db: Session, redis, payment_no: str) -> dict:
    payment = db.execute(select(Payment).where(Payment.payment_no == payment_no)).scalar_one_or_none()
    if payment is None:
        return {"result": "not_found"}
    if payment.status == "success":
        return {"result": "duplicate"}
    info = gateway.query(redis, payment_no)
    if info["status"] != "SUCCESS" or not info["transaction_id"]:
        return {"result": "notpay"}
    payload = gateway.build_notify(payment_no, info["transaction_id"], payment.amount)
    return apply_notify(db, payload)


def mock_confirm(db: Session, redis, user: User, payment_no: str, mode: str) -> dict:
    payment = db.execute(select(Payment).where(Payment.payment_no == payment_no)).scalar_one_or_none()
    if payment is None:
        raise BizError("not_found", "支付单不存在", 404)
    order = db.get(Order, payment.order_id)
    if order is None or order.user_id != user.id:
        raise BizError("not_found", "支付单不存在", 404)
    try:
        txn = gateway.mark_user_paid(redis, payment_no)
    except KeyError as exc:
        raise BizError("not_found", "请先预下单", 404) from exc
    if mode == "drop":
        return {"result": "dropped", "payment_no": payment_no, "transaction_id": txn}
    payload = gateway.build_notify(payment_no, txn, payment.amount)
    result = apply_notify(db, payload)
    result["payment_no"] = payment_no
    return result


def reconcile(db: Session, day: str) -> dict:
    start = datetime.strptime(day, "%Y-%m-%d")
    end = start + timedelta(days=1)
    paid_status = ("paid", "fulfilling", "completed", "refunding", "refunded")
    payments = db.execute(
        select(Payment).where(Payment.status == "success", Payment.paid_at >= start, Payment.paid_at < end)
    ).scalars().all()
    orders = db.execute(
        select(Order).where(Order.paid_at >= start, Order.paid_at < end, Order.status.in_(paid_status))
    ).scalars().all()
    pay_order_ids = {row.order_id for row in payments}
    missing_order = []
    amount_mismatch = []
    for payment in payments:
        order = db.get(Order, payment.order_id)
        if order is None or order.status not in paid_status:
            missing_order.append({"payment_no": payment.payment_no, "order_id": payment.order_id, "order_status": order.status if order else None})
        elif order.pay_amount != payment.amount:
            amount_mismatch.append({"payment_no": payment.payment_no, "order_no": order.order_no, "pay_amount": order.pay_amount, "payment_amount": payment.amount})
    missing_payment = [
        {"order_no": order.order_no, "pay_amount": order.pay_amount}
        for order in orders
        if order.id not in pay_order_ids
    ]
    return {
        "date": day,
        "matched": len(payments) - len(missing_order) - len(amount_mismatch),
        "missing_order": missing_order,
        "missing_payment": missing_payment,
        "amount_mismatch": amount_mismatch,
    }


def create_aftersale(db: Session, user: User, order_no: str, reason: str) -> dict:
    order = get_user_order(db, user.id, order_no)
    if order.status != "paid":
        raise BizError("status", "只有已支付订单可以申请退款", 409)
    existing = db.execute(
        select(AfterSale).where(AfterSale.order_id == order.id, AfterSale.status.in_(("applying", "refunding", "refunded")))
    ).scalars().first()
    if existing:
        return _aftersale_dict(existing)
    row = AfterSale(aftersale_no=new_no("A"), order_id=order.id, status="applying", reason=reason[:255], amount=order.pay_amount)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _aftersale_dict(row)


def _aftersale_dict(row: AfterSale) -> dict:
    return {"id": row.id, "aftersale_no": row.aftersale_no, "status": row.status, "reason": row.reason, "amount": row.amount}


def _success_payment(db: Session, order_id: int) -> Payment:
    payment = db.execute(select(Payment).where(Payment.order_id == order_id, Payment.status == "success")).scalars().first()
    if payment is None:
        raise BizError("payment", "没有成功的支付单", 409)
    return payment


def approve_aftersale(db: Session, redis, aftersale_id: int) -> dict:
    row = db.get(AfterSale, aftersale_id)
    if row is None:
        raise BizError("not_found", "售后单不存在", 404)
    if row.status == "refunding":
        refund = db.execute(select(Refund).where(Refund.aftersale_id == row.id)).scalars().first()
        return {"aftersale": _aftersale_dict(row), "refund_no": refund.refund_no if refund else None}
    if row.status != "applying":
        raise BizError("status", "售后单不可审核", 409)
    order = db.get(Order, row.order_id)
    if order.status != "paid":
        raise BizError("status", "订单状态不可退款", 409)
    payment = _success_payment(db, order.id)
    refund = Refund(
        refund_no=new_no("R"),
        payment_id=payment.id,
        order_id=order.id,
        aftersale_id=row.id,
        amount=row.amount,
        status="created",
    )
    db.add(refund)
    db.flush()
    channel_id = gateway.request_refund(redis, payment.payment_no, refund.refund_no, refund.amount)
    cas_order(db, order, "paid", "refunding")
    refund.status = "processing"
    refund.channel_refund_id = channel_id
    row.status = "refunding"
    db.commit()
    return {"aftersale": _aftersale_dict(row), "refund_no": refund.refund_no, "channel_refund_id": channel_id}


def apply_refund_notify(db: Session, payload: dict) -> dict:
    try:
        amount = int(payload.get("amount"))
    except (TypeError, ValueError):
        amount = -1
    if not gateway.verify_params(payload):
        _write_log(db, payload, verify_ok=0, amount_ok=0, duplicate=0, result="bad_sign")
        db.commit()
        return {"result": "bad_sign"}
    refund = db.execute(select(Refund).where(Refund.refund_no == str(payload.get("refund_no") or ""))).scalar_one_or_none()
    if refund is None:
        _write_log(db, payload, verify_ok=1, amount_ok=0, duplicate=0, result="not_found")
        db.commit()
        return {"result": "not_found"}
    if amount != refund.amount:
        _write_log(db, payload, verify_ok=1, amount_ok=0, duplicate=0, result="amount_mismatch")
        db.commit()
        return {"result": "amount_mismatch"}
    if refund.status == "success":
        _write_log(db, payload, verify_ok=1, amount_ok=1, duplicate=1, result="duplicate")
        db.commit()
        return {"result": "duplicate"}
    channel_id = str(payload.get("channel_refund_id") or "")
    result = db.execute(
        update(Refund)
        .where(Refund.id == refund.id, Refund.status == "processing")
        .values(status="success", channel_refund_id=channel_id or refund.channel_refund_id)
    )
    if result.rowcount != 1:
        _write_log(db, payload, verify_ok=1, amount_ok=1, duplicate=1, result="duplicate")
        db.commit()
        return {"result": "duplicate"}
    order = db.get(Order, refund.order_id)
    cas_order(db, order, "refunding", "refunded")
    for item in _order_items(db, order.id):
        restock_sold(db, item.sku_id, item.qty)
    aftersale = db.get(AfterSale, refund.aftersale_id)
    if aftersale:
        aftersale.status = "refunded"
    _write_log(db, payload, verify_ok=1, amount_ok=1, duplicate=0, result="refund_success")
    db.commit()
    return {"result": "refund_success"}


def reject_aftersale(db: Session, aftersale_id: int) -> dict:
    row = db.get(AfterSale, aftersale_id)
    if row is None:
        raise BizError("not_found", "售后单不存在", 404)
    order = db.get(Order, row.order_id)
    if row.status == "applying":
        row.status = "rejected"
        db.commit()
        return _aftersale_dict(row)
    if row.status != "refunding":
        raise BizError("status", "售后单不可拒绝", 409)
    cas_order(db, order, "refunding", "paid")
    row.status = "rejected"
    refund = db.execute(select(Refund).where(Refund.aftersale_id == row.id, Refund.status == "processing")).scalars().first()
    if refund:
        refund.status = "failed"
    db.commit()
    return _aftersale_dict(row)


def mock_refund(db: Session, redis, user: User, aftersale_id: int) -> dict:
    row = db.get(AfterSale, aftersale_id)
    if row is None:
        raise BizError("not_found", "售后单不存在", 404)
    order = db.get(Order, row.order_id)
    if order is None or order.user_id != user.id:
        raise BizError("not_found", "售后单不存在", 404)
    if row.status == "refunded":
        return {"result": "duplicate"}
    if row.status == "applying":
        approve_aftersale(db, redis, row.id)
        db.refresh(row)
    refund = db.execute(select(Refund).where(Refund.aftersale_id == row.id)).scalars().first()
    if refund is None or not refund.channel_refund_id:
        raise BizError("refund", "退款单未生成", 409)
    payload = gateway.build_refund_notify(refund.refund_no, refund.channel_refund_id, refund.amount)
    return apply_refund_notify(db, payload)


def order_view(db: Session, user: User, order_no: str) -> dict:
    order = get_user_order(db, user.id, order_no)
    return serialize_order(db, order)

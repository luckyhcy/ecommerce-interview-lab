import time

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import BizError
from app.metrics import note_checkout
from app.models import (
    Address,
    CouponTemplate,
    GroupActivity,
    GroupMember,
    GroupOrder,
    Order,
    SeckillActivity,
    SeckillTicket,
    User,
    UserCoupon,
)
from app.seckill import deduct_seckill, restore_seckill, warm
from app.services.trade import create_order, serialize_order
from app.util import utcnow


def list_templates(db: Session) -> list[dict]:
    now = utcnow()
    rows = db.execute(
        select(CouponTemplate).where(CouponTemplate.status == "on", CouponTemplate.start_at <= now, CouponTemplate.end_at >= now)
    ).scalars().all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "threshold": row.threshold,
            "discount": row.discount,
            "total": row.total,
            "claimed": row.claimed,
        }
        for row in rows
    ]


def claim_coupon(db: Session, user: User, template_id: int) -> dict:
    template = db.get(CouponTemplate, template_id)
    now = utcnow()
    if template is None or template.status != "on" or not (template.start_at <= now <= template.end_at):
        raise BizError("coupon", "优惠券不可领取", 404)
    owned = db.execute(
        select(UserCoupon).where(UserCoupon.user_id == user.id, UserCoupon.template_id == template.id, UserCoupon.status == "unused")
    ).scalar_one_or_none()
    if owned:
        return {"id": owned.id, "status": owned.status, "template_id": template.id}
    result = db.execute(
        update(CouponTemplate)
        .where(CouponTemplate.id == template.id, CouponTemplate.claimed < CouponTemplate.total)
        .values(claimed=CouponTemplate.claimed + 1)
    )
    if result.rowcount != 1:
        raise BizError("coupon", "优惠券已领完", 409)
    coupon = UserCoupon(user_id=user.id, template_id=template.id, status="unused")
    db.add(coupon)
    db.commit()
    db.refresh(coupon)
    return {"id": coupon.id, "status": coupon.status, "template_id": template.id}


def list_seckill(db: Session) -> list[dict]:
    rows = db.execute(select(SeckillActivity).where(SeckillActivity.status == "on").order_by(SeckillActivity.id)).scalars().all()
    return [
        {
            "id": row.id,
            "sku_id": row.sku_id,
            "title": row.title,
            "seckill_price": row.seckill_price,
            "stock": row.stock,
            "start_at": row.start_at.isoformat(),
            "end_at": row.end_at.isoformat(),
        }
        for row in rows
    ]


def warm_activity(db: Session, redis, activity_id: int) -> dict:
    activity = db.get(SeckillActivity, activity_id)
    if activity is None:
        raise BizError("not_found", "活动不存在", 404)
    warm(redis, activity.id, activity.stock)
    return {"id": activity.id, "stock": activity.stock}


def _ticket_dict(db: Session, ticket: SeckillTicket) -> dict:
    order_no = None
    if ticket.order_id:
        order = db.get(Order, ticket.order_id)
        order_no = order.order_no if order else None
    return {"id": ticket.id, "status": ticket.status, "order_no": order_no, "reason": ticket.reason, "activity_id": ticket.activity_id}


def rush(db: Session, redis, user: User, activity_id: int, address_id: int) -> dict:
    activity = db.get(SeckillActivity, activity_id)
    now = utcnow()
    if activity is None or activity.status != "on" or not (activity.start_at <= now <= activity.end_at):
        raise BizError("activity", "秒杀活动不可用", 404)
    address = db.get(Address, address_id)
    if address is None or address.user_id != user.id:
        raise BizError("address", "地址不存在", 400)
    existing = db.execute(
        select(SeckillTicket).where(SeckillTicket.activity_id == activity.id, SeckillTicket.user_id == user.id)
    ).scalar_one_or_none()
    if existing and existing.status == "success":
        raise BizError("already", "已经抢到", 409)
    if existing and existing.status == "pending":
        return _ticket_dict(db, existing)
    if existing and existing.status == "failed":
        db.delete(existing)
        db.flush()

    bucket = int(time.time())
    limit_key = f"seckill:rl:{activity.id}:{bucket}"
    current = int(redis.incr(limit_key))
    redis.expire(limit_key, 2)
    if current > activity.rate_limit:
        raise BizError("rate_limited", "活动太火爆，请稍后再试", 429)

    code = deduct_seckill(redis, activity.id, user.id, 1)
    if code == -1:
        raise BizError("already", "已经参与过", 409)
    if code == -2:
        raise BizError("not_ready", "活动库存未预热", 409)
    if code == -3:
        raise BizError("sold_out", "已售罄", 409)

    ticket = SeckillTicket(activity_id=activity.id, user_id=user.id, status="pending")
    try:
        db.add(ticket)
        db.flush()
        from app.models import Outbox

        db.add(Outbox(topic="seckill_persist", payload={"ticket_id": ticket.id, "address_id": address.id}, status="pending", available_at=utcnow()))
        db.commit()
    except IntegrityError:
        db.rollback()
        restore_seckill(redis, activity.id, user.id, 1)
        raise BizError("already", "已经参与过", 409) from None
    except Exception:
        db.rollback()
        restore_seckill(redis, activity.id, user.id, 1)
        raise
    db.refresh(ticket)
    return _ticket_dict(db, ticket)


def persist_seckill(db: Session, redis, ticket_id: int, address_id: int) -> None:
    lock_key = f"seckill:lock:{ticket_id}"
    if not redis.set(lock_key, "1", nx=True, ex=30):
        return
    try:
        ticket = db.get(SeckillTicket, ticket_id)
        if ticket is None or ticket.status in ("success", "failed"):
            return
        activity = db.get(SeckillActivity, ticket.activity_id)
        user = db.get(User, ticket.user_id)
        address = db.get(Address, address_id)
        if activity is None or user is None or address is None or address.user_id != user.id:
            if ticket.status != "success":
                ticket.status = "failed"
                ticket.reason = "address"
                if activity and user:
                    restore_seckill(redis, activity.id, user.id, 1)
            return
        try:
            with db.begin_nested():
                order, created = create_order(
                    db,
                    user=user,
                    address=address,
                    items=[{"sku_id": activity.sku_id, "qty": 1}],
                    idempotency_key=f"seckill-{activity.id}-{user.id}",
                    scene="seckill",
                    activity_id=activity.id,
                    commit=False,
                )
                ticket.status = "success"
                ticket.order_id = order.id
                ticket.reason = ""
            if created:
                note_checkout()
        except BizError as exc:
            ticket.status = "failed"
            ticket.reason = exc.code
            restore_seckill(redis, activity.id, user.id, 1)
    finally:
        redis.delete(lock_key)


def get_ticket(db: Session, user: User, ticket_id: int) -> dict:
    ticket = db.get(SeckillTicket, ticket_id)
    if ticket is None or ticket.user_id != user.id:
        raise BizError("not_found", "秒杀单不存在", 404)
    return _ticket_dict(db, ticket)


def list_groups(db: Session) -> list[dict]:
    rows = db.execute(select(GroupActivity).where(GroupActivity.status == "on")).scalars().all()
    result = []
    for row in rows:
        opened = db.execute(select(func.count()).select_from(GroupOrder).where(GroupOrder.activity_id == row.id, GroupOrder.status == "open")).scalar_one()
        result.append(
            {
                "id": row.id,
                "sku_id": row.sku_id,
                "title": row.title,
                "group_price": row.group_price,
                "group_size": row.group_size,
                "open_groups": int(opened),
            }
        )
    return result


def list_open_groups(db: Session, activity_id: int) -> list[dict]:
    rows = db.execute(select(GroupOrder).where(GroupOrder.activity_id == activity_id, GroupOrder.status == "open")).scalars().all()
    return [{"id": row.id, "current_size": row.current_size, "leader_user_id": row.leader_user_id, "status": row.status} for row in rows]


def _group_payload(db: Session, group: GroupOrder, order: Order) -> dict:
    return {"group_id": group.id, "status": group.status, "current_size": group.current_size, "order": serialize_order(db, order)}


def open_group(db: Session, user: User, activity_id: int, address_id: int, idempotency_key: str) -> dict:
    activity = db.get(GroupActivity, activity_id)
    now = utcnow()
    if activity is None or activity.status != "on" or not (activity.start_at <= now <= activity.end_at):
        raise BizError("activity", "拼团活动不可用", 404)
    address = db.get(Address, address_id)
    if address is None or address.user_id != user.id:
        raise BizError("address", "地址不存在", 400)
    if not idempotency_key:
        raise BizError("idempotency", "缺少 Idempotency-Key", 400)
    existing = db.execute(select(Order).where(Order.user_id == user.id, Order.idempotency_key == idempotency_key)).scalar_one_or_none()
    if existing:
        member = db.execute(select(GroupMember).where(GroupMember.order_id == existing.id)).scalar_one_or_none()
        group = db.get(GroupOrder, member.group_order_id) if member else None
        if group:
            return _group_payload(db, group, existing)
    group = GroupOrder(activity_id=activity.id, leader_user_id=user.id, status="open", current_size=0)
    db.add(group)
    db.flush()
    order, created = create_order(
        db,
        user=user,
        address=address,
        items=[{"sku_id": activity.sku_id, "qty": 1}],
        idempotency_key=idempotency_key,
        scene="group",
        activity_id=activity.id,
        commit=False,
    )
    db.add(GroupMember(group_order_id=group.id, user_id=user.id, order_id=order.id))
    db.commit()
    if created:
        note_checkout()
    db.refresh(group)
    db.refresh(order)
    return _group_payload(db, group, order)


def join_group(db: Session, user: User, group_id: int, address_id: int, idempotency_key: str) -> dict:
    group = db.get(GroupOrder, group_id)
    if group is None or group.status != "open":
        raise BizError("group", "团不存在或已结束", 409)
    activity = db.get(GroupActivity, group.activity_id)
    address = db.get(Address, address_id)
    if address is None or address.user_id != user.id:
        raise BizError("address", "地址不存在", 400)
    if not idempotency_key:
        raise BizError("idempotency", "缺少 Idempotency-Key", 400)
    member = db.execute(select(GroupMember).where(GroupMember.group_order_id == group.id, GroupMember.user_id == user.id)).scalar_one_or_none()
    if member:
        order = db.get(Order, member.order_id)
        return _group_payload(db, group, order)
    joined = db.execute(select(func.count()).select_from(GroupMember).where(GroupMember.group_order_id == group.id)).scalar_one()
    if int(joined) >= activity.group_size:
        raise BizError("group", "团已满", 409)
    order, created = create_order(
        db,
        user=user,
        address=address,
        items=[{"sku_id": activity.sku_id, "qty": 1}],
        idempotency_key=idempotency_key,
        scene="group",
        activity_id=activity.id,
        commit=False,
    )
    db.add(GroupMember(group_order_id=group.id, user_id=user.id, order_id=order.id))
    db.commit()
    if created:
        note_checkout()
    db.refresh(group)
    return _group_payload(db, group, order)


def bind_inviter(db: Session, user: User, invite_code: str) -> dict:
    if user.inviter_id:
        raise BizError("bound", "已经绑定过邀请人", 409)
    inviter = db.execute(select(User).where(User.invite_code == invite_code.strip())).scalar_one_or_none()
    if inviter is None or inviter.id == user.id:
        raise BizError("inviter", "邀请码无效", 400)
    user.inviter_id = inviter.id
    db.commit()
    return {"inviter_id": inviter.id, "invite_code": inviter.invite_code}

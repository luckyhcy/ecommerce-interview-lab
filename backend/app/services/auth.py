import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.errors import BizError
from app.models import Address, SubscriptionLog, User


def _user_dict(user: User) -> dict:
    return {
        "id": user.id,
        "openid": user.openid,
        "nickname": user.nickname,
        "phone": user.phone,
        "avatar": user.avatar,
        "invite_code": user.invite_code,
        "inviter_id": user.inviter_id,
    }


def login(db: Session, redis, code: str) -> dict:
    """开发环境把 code 当成 openid。生产这里调用 jscode2session。"""
    code = code.strip()
    if not code:
        raise BizError("code", "缺少登录 code", 400)
    openid = f"mock-{code}"
    user = db.execute(select(User).where(User.openid == openid)).scalar_one_or_none()
    if user is None:
        user = User(openid=openid, nickname=code, invite_code=secrets.token_hex(4))
        db.add(user)
        db.commit()
        db.refresh(user)
    token = secrets.token_urlsafe(24)
    redis.setex(f"session:{token}", settings.session_ttl_seconds, str(user.id))
    return {"token": token, "user": _user_dict(user)}


def current_user(db: Session, redis, authorization: str | None) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise BizError("unauthorized", "请先登录", 401)
    token = authorization.split(" ", 1)[1].strip()
    user_id = redis.get(f"session:{token}")
    if not user_id:
        raise BizError("unauthorized", "登录已过期", 401)
    user = db.get(User, int(user_id))
    if user is None:
        raise BizError("unauthorized", "用户不存在", 401)
    return user


def bind_phone(db: Session, user: User, phone_code: str) -> dict:
    phone = phone_code.strip()
    if not (phone.isdigit() and len(phone) == 11):
        raise BizError("phone", "开发环境传 11 位手机号。生产环境用 session_key 解密微信手机号 code", 400)
    user.phone = phone
    db.commit()
    return _user_dict(user)


def address_dict(row: Address) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "phone": row.phone,
        "province": row.province,
        "city": row.city,
        "district": row.district,
        "detail": row.detail,
        "is_default": row.is_default,
    }


def list_addresses(db: Session, user_id: int) -> list[dict]:
    rows = db.execute(select(Address).where(Address.user_id == user_id).order_by(Address.id.desc())).scalars().all()
    return [address_dict(row) for row in rows]


def save_address(db: Session, user_id: int, payload: dict, address_id: int | None = None) -> dict:
    if address_id is None:
        row = Address(user_id=user_id, **payload)
        if payload.get("is_default"):
            _clear_default(db, user_id)
        elif db.execute(select(Address).where(Address.user_id == user_id)).first() is None:
            row.is_default = 1
        db.add(row)
    else:
        row = db.get(Address, address_id)
        if row is None or row.user_id != user_id:
            raise BizError("not_found", "地址不存在", 404)
        if payload.get("is_default"):
            _clear_default(db, user_id)
        for key, value in payload.items():
            setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return address_dict(row)


def delete_address(db: Session, user_id: int, address_id: int) -> None:
    row = db.get(Address, address_id)
    if row is None or row.user_id != user_id:
        raise BizError("not_found", "地址不存在", 404)
    db.delete(row)
    db.commit()


def _clear_default(db: Session, user_id: int) -> None:
    rows = db.execute(select(Address).where(Address.user_id == user_id, Address.is_default == 1)).scalars().all()
    for row in rows:
        row.is_default = 0


def log_subscription(db: Session, user_id: int, template_id: str, status: str) -> dict:
    row = SubscriptionLog(user_id=user_id, template_id=template_id, status=status)
    db.add(row)
    db.commit()
    return {"id": row.id, "template_id": template_id, "status": status}


def require_admin(token: str) -> None:
    if token != settings.admin_token:
        raise BizError("forbidden", "需要管理令牌", 403)

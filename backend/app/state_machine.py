"""订单状态机。非法迁移在领域层直接拒绝，服务层再用条件更新落地。"""

from app.errors import IllegalTransition

ALLOWED: dict[str, set[str]] = {
    "created": {"pending_pay"},
    "pending_pay": {"paid", "closed"},
    "paid": {"fulfilling", "refunding"},
    "fulfilling": {"completed"},
    "refunding": {"refunded", "paid"},
    "completed": set(),
    "closed": set(),
    "refunded": set(),
}


def transit(src: str, dst: str) -> str:
    if dst not in ALLOWED.get(src, set()):
        raise IllegalTransition(src, dst)
    return dst

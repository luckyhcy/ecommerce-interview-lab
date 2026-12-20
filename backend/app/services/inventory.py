from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.errors import BizError
from app.models import Inventory


def lock_stock(db: Session, sku_id: int, qty: int) -> None:
    result = db.execute(
        update(Inventory)
        .where(Inventory.sku_id == sku_id, Inventory.available >= qty)
        .values(available=Inventory.available - qty, locked=Inventory.locked + qty)
    )
    if result.rowcount != 1:
        raise BizError("out_of_stock", "库存不足", 409)


def release_lock(db: Session, sku_id: int, qty: int) -> None:
    result = db.execute(
        update(Inventory)
        .where(Inventory.sku_id == sku_id, Inventory.locked >= qty)
        .values(locked=Inventory.locked - qty, available=Inventory.available + qty)
    )
    if result.rowcount != 1:
        raise BizError("stock_state", "释放锁定库存失败", 409)


def commit_sold(db: Session, sku_id: int, qty: int) -> None:
    result = db.execute(
        update(Inventory)
        .where(Inventory.sku_id == sku_id, Inventory.locked >= qty)
        .values(locked=Inventory.locked - qty, sold=Inventory.sold + qty)
    )
    if result.rowcount != 1:
        raise BizError("stock_state", "扣减锁定库存失败", 409)


def restock_sold(db: Session, sku_id: int, qty: int) -> None:
    result = db.execute(
        update(Inventory)
        .where(Inventory.sku_id == sku_id, Inventory.sold >= qty)
        .values(sold=Inventory.sold - qty, available=Inventory.available + qty)
    )
    if result.rowcount != 1:
        raise BizError("stock_state", "回补库存失败", 409)


def get_available(db: Session, sku_id: int) -> int:
    row = db.execute(select(Inventory).where(Inventory.sku_id == sku_id)).scalar_one_or_none()
    return row.available if row else 0

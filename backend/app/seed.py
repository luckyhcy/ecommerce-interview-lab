"""演示数据。重复执行不会插第二份。"""

from datetime import timedelta

from sqlalchemy import func, select

from app.db import Base, SessionLocal, engine
from app.models import (
    Category,
    CategoryAttribute,
    CouponTemplate,
    GroupActivity,
    Inventory,
    Promotion,
    SeckillActivity,
    Sku,
    SkuAttributeValue,
    Spu,
)
from app.seckill import warm
from app.util import utcnow


def seed(db, redis=None) -> bool:
    exists = db.execute(select(func.count()).select_from(Category)).scalar_one()
    if exists:
        if redis is not None:
            _warm_existing(db, redis)
        return False
    now = utcnow()
    start = now - timedelta(days=1)
    end = now + timedelta(days=7)

    digital = Category(name="数码", sort=1)
    clothes = Category(name="服饰", sort=2)
    db.add_all([digital, clothes])
    db.flush()
    color_digital = CategoryAttribute(category_id=digital.id, name="颜色", sort=1)
    color_clothes = CategoryAttribute(category_id=clothes.id, name="颜色", sort=1)
    size_clothes = CategoryAttribute(category_id=clothes.id, name="尺码", sort=2)
    db.add_all([color_digital, color_clothes, size_clothes])
    db.flush()

    case = Spu(
        category_id=digital.id,
        title="磁吸手机壳",
        subtitle="秒杀款，透明防摔",
        cover="https://picsum.photos/seed/case/600/600",
        detail="实验商品。详情页用来演示 SKU 选择器、骨架屏和立即购买。",
        status="on",
    )
    shirt = Spu(
        category_id=clothes.id,
        title="重磅短袖 T 恤",
        subtitle="限时折扣 / 拼团同款",
        cover="https://picsum.photos/seed/shirt/600/600",
        detail="实验商品。结算页会叠限时折扣、满减和优惠券。",
        status="on",
    )
    db.add_all([case, shirt])
    db.flush()

    def add_sku(spu, code, sale, market, stock, specs):
        sku = Sku(spu_id=spu.id, sku_code=code, sale_price=sale, market_price=market, status="on")
        db.add(sku)
        db.flush()
        db.add(Inventory(sku_id=sku.id, available=stock, locked=0, sold=0))
        for attr, value in specs:
            db.add(SkuAttributeValue(sku_id=sku.id, attribute_id=attr.id, value=value))
        return sku

    case_red = add_sku(case, "CASE-RED", 5900, 9900, 100, [(color_digital, "红")])
    add_sku(case, "CASE-BLUE", 5900, 9900, 80, [(color_digital, "蓝")])
    shirt_white_m = add_sku(shirt, "TS-WH-M", 12900, 19900, 50, [(color_clothes, "白"), (size_clothes, "M")])
    add_sku(shirt, "TS-WH-L", 12900, 19900, 40, [(color_clothes, "白"), (size_clothes, "L")])
    add_sku(shirt, "TS-BK-M", 12900, 19900, 40, [(color_clothes, "黑"), (size_clothes, "M")])
    add_sku(shirt, "TS-BK-L", 12900, 19900, 30, [(color_clothes, "黑"), (size_clothes, "L")])

    db.add(
        Promotion(
            type="limited_discount",
            name="T 恤白色 M 限时价",
            config={"sku_prices": {str(shirt_white_m.id): 9900}},
            start_at=start,
            end_at=end,
            status="on",
        )
    )
    db.add(
        Promotion(
            type="full_reduction",
            name="满 100 减 10",
            config={"threshold": 10000, "reduction": 1000},
            start_at=start,
            end_at=end,
            status="on",
        )
    )
    db.add(CouponTemplate(name="满 50 减 5", threshold=5000, discount=500, total=1000, claimed=0, start_at=start, end_at=end, status="on"))
    seckill = SeckillActivity(
        sku_id=case_red.id,
        title="手机壳 9.9 秒杀",
        seckill_price=990,
        stock=10,
        start_at=start,
        end_at=end,
        status="on",
        rate_limit=2000,
    )
    db.add(seckill)
    db.add(
        GroupActivity(
            sku_id=shirt_white_m.id,
            title="T 恤 2 人团",
            group_price=7900,
            group_size=2,
            start_at=start,
            end_at=end,
            status="on",
        )
    )
    db.commit()
    if redis is not None:
        warm(redis, seckill.id, seckill.stock)
        _warm_catalog_bloom(db, redis)
    return True


def _warm_catalog_bloom(db, redis) -> None:
    from app.bloom import warm as warm_bloom

    ids = list(db.execute(select(Spu.id).where(Spu.status == "on")).scalars().all())
    warm_bloom(redis, ids)


def _warm_existing(db, redis) -> None:
    rows = db.execute(select(SeckillActivity).where(SeckillActivity.status == "on")).scalars().all()
    for row in rows:
        key = f"seckill:stock:{row.id}"
        if redis.get(key) is None:
            warm(redis, row.id, row.stock)
    _warm_catalog_bloom(db, redis)


def init_and_seed() -> None:
    import app.models  # noqa: F401

    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        redis = None
        try:
            from app.redis_client import get_redis

            client = get_redis()
            client.ping()
            redis = client
        except Exception:
            redis = None
        seed(db, redis)
    finally:
        db.close()


if __name__ == "__main__":
    init_and_seed()

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from app.models import Address, Inventory, Order, SeckillActivity, SeckillTicket, User
from app.seckill import deduct_seckill, warm
from app.services.marketing import persist_seckill, rush
from tests.helpers import add_sku, login


def test_lua_contract_return_codes():
    import fakeredis

    redis = fakeredis.FakeRedis(decode_responses=True)
    assert deduct_seckill(redis, 7, 1) == -2
    warm(redis, 7, 2)
    assert deduct_seckill(redis, 7, 1) == 1
    assert deduct_seckill(redis, 7, 1) == -1
    assert deduct_seckill(redis, 7, 2) == 0
    assert deduct_seckill(redis, 7, 3) == -3


def test_concurrent_deduct_does_not_oversell():
    import fakeredis

    redis = fakeredis.FakeRedis(decode_responses=True)
    warm(redis, 9, 10)

    def buy(user_id):
        return deduct_seckill(redis, 9, user_id, 1)

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(buy, range(40)))
    success = [item for item in results if item >= 0]
    assert len(success) == 10
    assert int(redis.get("seckill:stock:9")) == 0
    assert redis.scard("seckill:users:9") == 10


def test_same_user_cannot_take_two_tickets(ctx):
    client, Session, redis = ctx["client"], ctx["Session"], ctx["redis"]
    headers, user = login(client, "seckiller")
    sku_id = add_sku(Session, stock=20, code="SKU-SK")
    address_id = client.post(
        "/api/addresses",
        headers=headers,
        json={"name": "李四", "phone": "13900139000", "detail": "南京路 1 号", "is_default": 1},
    ).json()["id"]
    db = Session()
    from datetime import timedelta

    from app.util import utcnow

    now = utcnow()
    activity = SeckillActivity(
        sku_id=sku_id,
        title="测试秒杀",
        seckill_price=100,
        stock=2,
        start_at=now - timedelta(hours=1),
        end_at=now + timedelta(hours=1),
        status="on",
        rate_limit=100,
    )
    db.add(activity)
    db.commit()
    activity_id = activity.id
    buyer = db.get(User, user["id"])
    address = db.get(Address, address_id)
    warm(redis, activity_id, 2)
    first = rush(db, redis, buyer, activity_id, address.id)
    second = rush(db, redis, buyer, activity_id, address.id)
    assert first["id"] == second["id"]
    assert int(redis.get(f"seckill:stock:{activity_id}")) == 1
    db.close()


def test_persist_failure_restores_redis_and_success_is_unique(ctx):
    client, Session, redis = ctx["client"], ctx["Session"], ctx["redis"]
    _headers, user = login(client, "persist")
    sku_id = add_sku(Session, stock=0, code="SKU-EMPTY")
    db = Session()
    from datetime import timedelta

    from app.util import utcnow

    now = utcnow()
    buyer = db.get(User, user["id"])
    address = Address(user_id=buyer.id, name="王五", phone="13700137000", detail="和平路 8 号", is_default=1)
    db.add(address)
    activity = SeckillActivity(
        sku_id=sku_id,
        title="无库存秒杀",
        seckill_price=100,
        stock=1,
        start_at=now - timedelta(hours=1),
        end_at=now + timedelta(hours=1),
        status="on",
        rate_limit=100,
    )
    db.add(activity)
    db.commit()
    warm(redis, activity.id, 1)
    ticket = rush(db, redis, buyer, activity.id, address.id)
    assert int(redis.get(f"seckill:stock:{activity.id}")) == 0
    persist_seckill(db, redis, ticket["id"], address.id)
    db.commit()
    saved = db.get(SeckillTicket, ticket["id"])
    assert saved.status == "failed"
    assert int(redis.get(f"seckill:stock:{activity.id}")) == 1
    assert redis.sismember(f"seckill:users:{activity.id}", str(buyer.id)) == 0

    db.execute(select(Inventory).where(Inventory.sku_id == sku_id)).scalar_one().available = 5
    db.commit()
    again = rush(db, redis, buyer, activity.id, address.id)
    persist_seckill(db, redis, again["id"], address.id)
    db.commit()
    saved = db.get(SeckillTicket, again["id"])
    assert saved.status == "success"
    order = db.get(Order, saved.order_id)
    assert order.pay_amount == 100
    assert order.scene == "seckill"
    persist_seckill(db, redis, again["id"], address.id)
    db.commit()
    assert db.execute(select(Order).where(Order.user_id == buyer.id, Order.scene == "seckill")).scalars().all().__len__() == 1
    db.close()

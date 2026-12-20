from sqlalchemy import select

from app import gateway
from app.models import Inventory, Order, Outbox, Payment
from app.services.outbox import poll_once
from tests.helpers import add_address, add_sku, login, place_order


def _inventory(Session, sku_id):
    db = Session()
    row = db.execute(select(Inventory).where(Inventory.sku_id == sku_id)).scalar_one()
    snapshot = (row.available, row.locked, row.sold)
    db.close()
    return snapshot


def test_order_idempotency_locks_stock_once(ctx):
    client, Session = ctx["client"], ctx["Session"]
    headers, _user = login(client)
    sku_id = add_sku(Session, stock=5)
    address_id = add_address(client, headers)
    first = place_order(client, headers, sku_id, address_id, "same-key")
    second = place_order(client, headers, sku_id, address_id, "same-key")
    assert first["order_no"] == second["order_no"]
    assert first["status"] == "pending_pay"
    assert _inventory(Session, sku_id) == (4, 1, 0)


def test_timeout_close_releases_stock(ctx):
    client, Session, redis = ctx["client"], ctx["Session"], ctx["redis"]
    headers, _user = login(client, "closer")
    sku_id = add_sku(Session, stock=5, code="SKU-CLOSE")
    address_id = add_address(client, headers)
    order = place_order(client, headers, sku_id, address_id, "close-1")
    db = Session()
    row = db.execute(select(Outbox).where(Outbox.topic == "order_timeout")).scalar_one()
    row.available_at = row.created_at
    db.commit()
    db.close()
    handled = poll_once(Session, redis)
    assert handled >= 1
    detail = client.get(f"/api/orders/{order['order_no']}", headers=headers)
    assert detail.json()["status"] == "closed"
    assert _inventory(Session, sku_id) == (5, 0, 0)


def test_notify_idempotent_and_rejects_bad_amount(ctx):
    client, Session = ctx["client"], ctx["Session"]
    headers, _user = login(client, "payer")
    sku_id = add_sku(Session, sale_price=2000, stock=5, code="SKU-PAY")
    address_id = add_address(client, headers)
    order = place_order(client, headers, sku_id, address_id, "pay-1")
    prepay = client.post("/api/payments/prepay", headers=headers, json={"order_no": order["order_no"]})
    assert prepay.status_code == 200, prepay.text
    payment_no = prepay.json()["payment_no"]
    amount = prepay.json()["amount"]

    bad = {"payment_no": payment_no, "transaction_id": "txn-bad", "amount": str(amount + 1), "timestamp": "1700000000"}
    bad["sign"] = gateway.sign_params(bad)
    mismatch = client.post("/api/payments/notify", json=bad)
    assert mismatch.json()["result"] == "amount_mismatch"
    assert client.get(f"/api/orders/{order['order_no']}", headers=headers).json()["status"] == "pending_pay"

    unsigned = {"payment_no": payment_no, "transaction_id": "txn-1", "amount": str(amount), "timestamp": "1700000000", "sign": "NOPE"}
    assert client.post("/api/payments/notify", json=unsigned).json()["result"] == "bad_sign"

    good = {"payment_no": payment_no, "transaction_id": "txn-1", "amount": str(amount), "timestamp": "1700000000"}
    good["sign"] = gateway.sign_params(good)
    first = client.post("/api/payments/notify", json=good)
    second = client.post("/api/payments/notify", json=good)
    assert first.json()["result"] == "success"
    assert second.json()["result"] == "duplicate"
    assert client.get(f"/api/orders/{order['order_no']}", headers=headers).json()["status"] == "paid"
    assert _inventory(Session, sku_id) == (4, 0, 1)

    db = Session()
    payments = db.execute(select(Payment).where(Payment.payment_no == payment_no)).scalars().all()
    orders = db.execute(select(Order).where(Order.order_no == order["order_no"])).scalars().all()
    db.close()
    assert len(payments) == 1 and payments[0].status == "success"
    assert len(orders) == 1 and orders[0].status == "paid"


def test_paid_callback_after_close_does_not_sell_stock(ctx):
    client, Session = ctx["client"], ctx["Session"]
    headers, _user = login(client, "race")
    sku_id = add_sku(Session, stock=3, code="SKU-RACE")
    address_id = add_address(client, headers)
    order = place_order(client, headers, sku_id, address_id, "race-1")
    prepay = client.post("/api/payments/prepay", headers=headers, json={"order_no": order["order_no"]}).json()
    cancelled = client.post(f"/api/orders/{order['order_no']}/cancel", headers=headers)
    assert cancelled.json()["status"] == "closed"
    payload = {
        "payment_no": prepay["payment_no"],
        "transaction_id": "txn-late",
        "amount": str(prepay["amount"]),
        "timestamp": "1700000000",
    }
    payload["sign"] = gateway.sign_params(payload)
    result = client.post("/api/payments/notify", json=payload)
    assert result.json()["result"] == "need_refund"
    assert client.get(f"/api/orders/{order['order_no']}", headers=headers).json()["status"] == "closed"
    assert _inventory(Session, sku_id) == (3, 0, 0)


def test_refund_notify_is_idempotent_and_restocks(ctx):
    client, Session = ctx["client"], ctx["Session"]
    headers, _user = login(client, "refunder")
    sku_id = add_sku(Session, stock=4, code="SKU-RFD")
    address_id = add_address(client, headers)
    order = place_order(client, headers, sku_id, address_id, "rfd-1")
    prepay = client.post("/api/payments/prepay", headers=headers, json={"order_no": order["order_no"]}).json()
    confirmed = client.post("/api/payments/mock/confirm", headers=headers, json={"payment_no": prepay["payment_no"], "mode": "notify"})
    assert confirmed.json()["result"] == "success"
    aftersale = client.post("/api/aftersales", headers=headers, json={"order_no": order["order_no"], "reason": "尺码不合适"})
    assert aftersale.status_code == 200, aftersale.text
    done = client.post(f"/api/aftersales/{aftersale.json()['id']}/mock-refund", headers=headers)
    again = client.post(f"/api/aftersales/{aftersale.json()['id']}/mock-refund", headers=headers)
    assert done.json()["result"] == "refund_success"
    assert again.json()["result"] == "duplicate"
    assert client.get(f"/api/orders/{order['order_no']}", headers=headers).json()["status"] == "refunded"
    assert _inventory(Session, sku_id) == (4, 0, 0)

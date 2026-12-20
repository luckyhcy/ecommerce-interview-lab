import pytest

from app.errors import IllegalTransition
from app.pricing import build_quote
from app.state_machine import transit


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        ("created", "pending_pay"),
        ("pending_pay", "paid"),
        ("pending_pay", "closed"),
        ("paid", "fulfilling"),
        ("fulfilling", "completed"),
        ("paid", "refunding"),
        ("refunding", "refunded"),
        ("refunding", "paid"),
    ],
)
def test_legal_transitions(src, dst):
    assert transit(src, dst) == dst


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        ("paid", "closed"),
        ("paid", "pending_pay"),
        ("closed", "paid"),
        ("completed", "refunding"),
        ("refunded", "paid"),
        ("pending_pay", "refunded"),
    ],
)
def test_illegal_transitions(src, dst):
    with pytest.raises(IllegalTransition):
        transit(src, dst)


def test_price_pipeline_activity_price_skips_other_discounts():
    normal = build_quote(
        [{"sku_id": 1, "qty": 2, "sale_price": 12900, "title": "T", "spec": ""}],
        limited_prices={1: 9900},
        full_rules=[{"threshold": 10000, "reduction": 1000}],
        coupon={"threshold": 5000, "discount": 500},
    )
    assert normal.limited_off == 6000
    assert normal.full_off == 1000
    assert normal.coupon_off == 500
    assert normal.pay_amount == 12900 * 2 - 6000 - 1000 - 500

    seckill = build_quote(
        [{"sku_id": 1, "qty": 1, "sale_price": 5900, "title": "壳", "spec": ""}],
        forced_prices={1: 990},
        limited_prices={1: 100},
        full_rules=[{"threshold": 100, "reduction": 50}],
        coupon={"threshold": 100, "discount": 50},
    )
    assert seckill.pay_amount == 990
    assert seckill.limited_off == 0
    assert seckill.coupon_off == 0

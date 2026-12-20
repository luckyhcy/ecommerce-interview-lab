"""价格管道：SKU 价 → 限时折扣 → 满减 → 优惠券。秒杀/拼团用活动价，不再叠加。"""

from dataclasses import dataclass, field


@dataclass
class PricedLine:
    sku_id: int
    qty: int
    sale_price: int
    unit_price: int
    line_amount: int
    title: str
    spec: str


@dataclass
class Quote:
    lines: list[PricedLine] = field(default_factory=list)
    goods_amount: int = 0
    activity_off: int = 0
    limited_off: int = 0
    full_off: int = 0
    coupon_off: int = 0
    pay_amount: int = 0
    discounts: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "lines": [
                {
                    "sku_id": line.sku_id,
                    "qty": line.qty,
                    "sale_price": line.sale_price,
                    "unit_price": line.unit_price,
                    "line_amount": line.line_amount,
                    "title": line.title,
                    "spec": line.spec,
                }
                for line in self.lines
            ],
            "goods_amount": self.goods_amount,
            "activity_off": self.activity_off,
            "limited_off": self.limited_off,
            "full_off": self.full_off,
            "coupon_off": self.coupon_off,
            "discount_amount": self.activity_off + self.limited_off + self.full_off + self.coupon_off,
            "pay_amount": self.pay_amount,
            "discounts": self.discounts,
        }


def build_quote(
    items: list[dict],
    *,
    forced_prices: dict[int, int] | None = None,
    limited_prices: dict[int, int] | None = None,
    full_rules: list[dict] | None = None,
    coupon: dict | None = None,
) -> Quote:
    """items: sku_id, qty, sale_price, title, spec。金额单位为分。"""
    quote = Quote()
    limited_prices = limited_prices or {}
    full_rules = full_rules or []
    activity = forced_prices is not None

    for item in items:
        sale = int(item["sale_price"])
        qty = int(item["qty"])
        unit = sale
        if activity:
            unit = int(forced_prices[item["sku_id"]])
        elif item["sku_id"] in limited_prices and limited_prices[item["sku_id"]] < unit:
            promo = int(limited_prices[item["sku_id"]])
            quote.limited_off += (unit - promo) * qty
            unit = promo
        line_amount = unit * qty
        quote.lines.append(
            PricedLine(
                sku_id=int(item["sku_id"]),
                qty=qty,
                sale_price=sale,
                unit_price=unit,
                line_amount=line_amount,
                title=item.get("title") or "",
                spec=item.get("spec") or "",
            )
        )
        quote.goods_amount += sale * qty

    merchandise = sum(line.line_amount for line in quote.lines)
    quote.activity_off = max(0, quote.goods_amount - merchandise - quote.limited_off)
    if not activity and full_rules:
        applicable = [rule for rule in full_rules if merchandise >= int(rule["threshold"])]
        if applicable:
            best = max(applicable, key=lambda rule: int(rule["reduction"]))
            quote.full_off = min(int(best["reduction"]), merchandise)
    after_full = merchandise - quote.full_off
    if not activity and coupon and after_full >= int(coupon["threshold"]):
        quote.coupon_off = min(int(coupon["discount"]), after_full)
    quote.pay_amount = merchandise - quote.full_off - quote.coupon_off
    if quote.activity_off:
        quote.discounts.append({"type": "activity_price", "amount": quote.activity_off})
    if quote.limited_off:
        quote.discounts.append({"type": "limited_discount", "amount": quote.limited_off})
    if quote.full_off:
        quote.discounts.append({"type": "full_reduction", "amount": quote.full_off})
    if quote.coupon_off:
        quote.discounts.append({"type": "coupon", "amount": quote.coupon_off})
    return quote

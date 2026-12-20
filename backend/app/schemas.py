from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    code: str


class PhoneIn(BaseModel):
    phone_code: str


class AddressIn(BaseModel):
    name: str
    phone: str
    province: str = ""
    city: str = ""
    district: str = ""
    detail: str
    is_default: int = 0


class SubscriptionIn(BaseModel):
    template_id: str
    status: str = "accept"


class CartIn(BaseModel):
    sku_id: int
    qty: int = 1


class CartQtyIn(BaseModel):
    qty: int


class CheckoutItem(BaseModel):
    sku_id: int
    qty: int = Field(gt=0)


class PreviewIn(BaseModel):
    items: list[CheckoutItem]
    user_coupon_id: int | None = None


class CreateOrderIn(BaseModel):
    address_id: int
    items: list[CheckoutItem]
    user_coupon_id: int | None = None
    quote_token: str


class PrepayIn(BaseModel):
    order_no: str


class NotifyIn(BaseModel):
    payment_no: str
    transaction_id: str
    amount: str
    timestamp: str = "1700000000"
    sign: str


class MockPayIn(BaseModel):
    payment_no: str
    mode: str = "notify"  # notify | drop


class AfterSaleIn(BaseModel):
    order_no: str
    reason: str = "不想要了"


class RefundNotifyIn(BaseModel):
    refund_no: str
    channel_refund_id: str
    amount: str
    timestamp: str = "1700000000"
    sign: str


class SkuPriceIn(BaseModel):
    sale_price: int = Field(gt=0)


class SeckillRushIn(BaseModel):
    address_id: int


class GroupOpenIn(BaseModel):
    address_id: int


class BindIn(BaseModel):
    invite_code: str

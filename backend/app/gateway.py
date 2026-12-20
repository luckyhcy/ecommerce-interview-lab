"""支付网关。Mock 按预下单、验签、查单、退款四步实现，签名算法是实验用 HMAC。

生产 JSAPI 换为微信支付 APIv3：商户私钥签名、平台证书验签，字段名不同，步骤相同。
网关状态放在 Redis，API 与 worker 才能看到同一笔支付。
"""

import hashlib
import hmac
import secrets

from app.config import settings


def sign_params(params: dict, key: str | None = None) -> str:
    secret = key or settings.wechat_sign_key
    pieces = []
    for name in sorted(params):
        if name == "sign":
            continue
        value = params[name]
        if value is None or value == "":
            continue
        pieces.append(f"{name}={value}")
    raw = "&".join(pieces) + f"&key={secret}"
    return hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest().upper()


def verify_params(params: dict, key: str | None = None) -> bool:
    given = str(params.get("sign") or "")
    if not given:
        return False
    expected = sign_params(params, key)
    return hmac.compare_digest(given, expected)


def _pay_key(payment_no: str) -> str:
    return f"wxpay:{payment_no}"


def _refund_key(refund_no: str) -> str:
    return f"wxrefund:{refund_no}"


def prepay(redis, payment_no: str, amount: int, openid: str) -> dict:
    prepay_id = "prepay_" + secrets.token_hex(8)
    redis.hset(
        _pay_key(payment_no),
        mapping={"amount": amount, "status": "prepay", "prepay_id": prepay_id, "openid": openid, "transaction_id": ""},
    )
    params = {
        "appId": "wx-mock-app",
        "timeStamp": "1700000000",
        "nonceStr": secrets.token_hex(8),
        "package": f"prepay_id={prepay_id}",
        "signType": "HMAC-SHA256",
    }
    params["paySign"] = sign_params(params)
    return {"prepay_id": prepay_id, "pay_params": params}


def mark_user_paid(redis, payment_no: str) -> str:
    """模拟用户在微信侧支付成功，但此时商户还没收到回调。"""
    data = redis.hgetall(_pay_key(payment_no))
    if not data:
        raise KeyError(payment_no)
    txn = data.get("transaction_id") or ("txn_" + secrets.token_hex(8))
    redis.hset(_pay_key(payment_no), mapping={"status": "paid", "transaction_id": txn})
    return txn


def query(redis, payment_no: str) -> dict:
    data = redis.hgetall(_pay_key(payment_no))
    if not data:
        return {"status": "NOTPAY"}
    return {
        "status": "SUCCESS" if data.get("status") == "paid" else "NOTPAY",
        "amount": int(data.get("amount") or 0),
        "transaction_id": data.get("transaction_id") or "",
        "payment_no": payment_no,
    }


def build_notify(payment_no: str, transaction_id: str, amount: int) -> dict:
    payload = {
        "payment_no": payment_no,
        "transaction_id": transaction_id,
        "amount": str(amount),
        "timestamp": "1700000000",
    }
    payload["sign"] = sign_params(payload)
    return payload


def request_refund(redis, payment_no: str, refund_no: str, amount: int) -> str:
    channel_refund_id = "rfd_" + secrets.token_hex(8)
    redis.hset(
        _refund_key(refund_no),
        mapping={
            "payment_no": payment_no,
            "amount": amount,
            "status": "processing",
            "channel_refund_id": channel_refund_id,
        },
    )
    return channel_refund_id


def build_refund_notify(refund_no: str, channel_refund_id: str, amount: int) -> dict:
    payload = {
        "refund_no": refund_no,
        "channel_refund_id": channel_refund_id,
        "amount": str(amount),
        "timestamp": "1700000000",
    }
    payload["sign"] = sign_params(payload)
    return payload

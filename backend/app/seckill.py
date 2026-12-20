"""秒杀库存：生产走 Redis Lua；当前 Redis 不支持 EVAL 时退化为进程内锁，便于本地测试。"""

import threading

_fallback_lock = threading.Lock()
_eval_supported: bool | None = None

# 返回值：>=0 剩余库存；-1 已买过；-2 未预热；-3 售罄
LUA_DEDUCT = """
local stock = tonumber(redis.call('GET', KEYS[1]) or '-1')
if redis.call('SISMEMBER', KEYS[2], ARGV[1]) == 1 then
  return -1
end
if stock < 0 then
  return -2
end
local qty = tonumber(ARGV[2])
if stock < qty then
  return -3
end
redis.call('DECRBY', KEYS[1], qty)
redis.call('SADD', KEYS[2], ARGV[1])
return stock - qty
"""

LUA_RESTORE = """
redis.call('INCRBY', KEYS[1], tonumber(ARGV[2]))
redis.call('SREM', KEYS[2], ARGV[1])
return 1
"""


def stock_key(activity_id: int) -> str:
    return f"seckill:stock:{activity_id}"


def users_key(activity_id: int) -> str:
    return f"seckill:users:{activity_id}"


def _supports_eval(redis) -> bool:
    global _eval_supported
    if _eval_supported is not None:
        return _eval_supported
    try:
        redis.eval("return 1", 0)
        _eval_supported = True
    except Exception:
        _eval_supported = False
    return _eval_supported


def warm(redis, activity_id: int, stock: int) -> None:
    redis.set(stock_key(activity_id), int(stock))
    redis.delete(users_key(activity_id))


def deduct_seckill(redis, activity_id: int, user_id: int, qty: int = 1) -> int:
    sk, uk = stock_key(activity_id), users_key(activity_id)
    if _supports_eval(redis):
        return int(redis.eval(LUA_DEDUCT, 2, sk, uk, str(user_id), int(qty)))
    return _deduct_fallback(redis, sk, uk, str(user_id), int(qty))


def restore_seckill(redis, activity_id: int, user_id: int, qty: int = 1) -> None:
    sk, uk = stock_key(activity_id), users_key(activity_id)
    if _supports_eval(redis):
        redis.eval(LUA_RESTORE, 2, sk, uk, str(user_id), int(qty))
        return
    with _fallback_lock:
        redis.incrby(sk, int(qty))
        redis.srem(uk, str(user_id))


def _deduct_fallback(redis, sk: str, uk: str, user_id: str, qty: int) -> int:
    with _fallback_lock:
        if redis.sismember(uk, user_id):
            return -1
        raw = redis.get(sk)
        stock = int(raw) if raw is not None else -1
        if stock < 0:
            return -2
        if stock < qty:
            return -3
        redis.decrby(sk, qty)
        redis.sadd(uk, user_id)
        return stock - qty

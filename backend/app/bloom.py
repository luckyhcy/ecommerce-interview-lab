"""商品 id 的布隆过滤器。用 Redis SETBIT，不依赖 RedisBloom 模块。

只有「可能存在」才查 MySQL。判定不存在则一定不存在（无漏判）。
误判会多查一次库，不会把真商品滤掉。种子数据和详情回源成功后把 id 加进来。
"""

import hashlib

BITS = 1 << 14
HASHES = 4
KEY = "bloom:spu"
READY = "bloom:spu:ready"


def _positions(member: str) -> list[int]:
    digest = hashlib.md5(member.encode()).digest()
    h1 = int.from_bytes(digest[:8], "big")
    h2 = int.from_bytes(digest[8:], "big") or 1
    return [(h1 + i * h2) % BITS for i in range(HASHES)]


def add(redis, spu_id: int) -> None:
    for pos in _positions(str(spu_id)):
        redis.setbit(KEY, pos, 1)


def might_contain(redis, spu_id: int) -> bool:
    return all(redis.getbit(KEY, pos) for pos in _positions(str(spu_id)))


def is_ready(redis) -> bool:
    return bool(redis.get(READY))


def warm(redis, spu_ids: list[int]) -> None:
    for spu_id in spu_ids:
        add(redis, spu_id)
    redis.set(READY, "1")

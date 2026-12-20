"""商品详情缓存：空值、布隆过滤器、过期时间错开。"""

import json

import pytest

from app.bloom import might_contain, warm
from app.errors import BizError
from app.models import Category, Spu
from app.services import catalog


def _spu(session_factory) -> int:
    db = session_factory()
    category = Category(name="数码", sort=1)
    db.add(category)
    db.flush()
    spu = Spu(category_id=category.id, title="手机壳", status="on")
    db.add(spu)
    db.commit()
    spu_id = spu.id
    db.close()
    return spu_id


def test_missing_detail_is_cached_and_second_read_skips_db(ctx, monkeypatch):
    redis = ctx["redis"]
    db = ctx["Session"]()
    calls = {"n": 0}

    def boom(*_args, **_kwargs):
        calls["n"] += 1
        raise BizError("not_found", "商品不存在", 404)

    monkeypatch.setattr(catalog, "build_detail", boom)
    with pytest.raises(BizError):
        catalog.get_detail(db, redis, 404)
    with pytest.raises(BizError):
        catalog.get_detail(db, redis, 404)
    db.close()
    assert calls["n"] == 1
    assert json.loads(redis.get("product:detail:404"))["_missing"] is True


def test_bloom_rejects_unknown_id_without_query(ctx, monkeypatch):
    redis = ctx["redis"]
    warm(redis, [1])
    monkeypatch.setattr(catalog, "build_detail", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("不应查库")))
    db = ctx["Session"]()
    with pytest.raises(BizError) as exc:
        catalog.get_detail(db, redis, 99999)
    db.close()
    assert exc.value.status == 404
    assert might_contain(redis, 1)
    assert not might_contain(redis, 99999)


def test_detail_ttl_is_staggered(ctx):
    redis = ctx["redis"]
    spu_id = _spu(ctx["Session"])
    db = ctx["Session"]()
    catalog.get_detail(db, redis, spu_id)
    db.close()
    ttl = redis.ttl(f"product:detail:{spu_id}")
    assert 60 <= ttl <= 74

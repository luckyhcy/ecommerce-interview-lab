from app.models import Category, CategoryAttribute, Inventory, Sku, SkuAttributeValue, Spu


def login(client, code="buyer"):
    response = client.post("/api/auth/login", json={"code": code})
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]


def add_sku(Session, sale_price=10000, stock=5, code="SKU-1"):
    db = Session()
    category = Category(name="测试类目", sort=1)
    db.add(category)
    db.flush()
    attr = CategoryAttribute(category_id=category.id, name="颜色", sort=1)
    db.add(attr)
    db.flush()
    spu = Spu(category_id=category.id, title="测试商品", subtitle="", cover="", detail="d", status="on")
    db.add(spu)
    db.flush()
    sku = Sku(spu_id=spu.id, sku_code=code, sale_price=sale_price, market_price=sale_price + 1000, status="on")
    db.add(sku)
    db.flush()
    db.add(SkuAttributeValue(sku_id=sku.id, attribute_id=attr.id, value="红"))
    db.add(Inventory(sku_id=sku.id, available=stock, locked=0, sold=0))
    db.commit()
    sku_id = sku.id
    db.close()
    return sku_id


def add_address(client, headers):
    response = client.post(
        "/api/addresses",
        headers=headers,
        json={"name": "张三", "phone": "13800138000", "province": "上海", "city": "上海", "district": "浦东", "detail": "世纪大道 1 号", "is_default": 1},
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def place_order(client, headers, sku_id, address_id, key, qty=1):
    preview = client.post("/api/checkout/preview", headers=headers, json={"items": [{"sku_id": sku_id, "qty": qty}]})
    assert preview.status_code == 200, preview.text
    token = preview.json()["token"]
    response = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": key},
        json={"address_id": address_id, "items": [{"sku_id": sku_id, "qty": qty}], "quote_token": token},
    )
    assert response.status_code == 200, response.text
    return response.json()

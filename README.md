# 怎么跑

后端是 FastAPI，小程序是 Taro（React + TypeScript）。金额全部用分。订单状态只允许 `app/state_machine.py` 里的迁移，并用 `UPDATE ... WHERE status=?` 落地。

## 测试

```bash
cd backend
python -m pip install -r requirements.txt
python -m pytest -q
```

覆盖状态机、价格管道、下单幂等、超时关单释放库存、支付验签 / 金额不符 / 重复回调、关单与支付并发、退款回补库存、秒杀不超卖和一人一单。

## 本地依赖与接口

本机 MySQL（3306）和 Redis（6379）已经接通。`backend/.env` 指向库 `ecommerce`、用户 `app` / `app`。在 `backend/` 下启动时会自动读这个文件：

```bash
cd backend
python -m uvicorn app.main:app --port 8000
```

本机没有 RabbitMQ。Outbox 发布失败后，API 进程里的轮询器会直接执行关单、秒杀落库和支付补偿。

要用 Docker 时，Compose 把 MySQL 映射到宿主机 `3307`，避免和本机 3306 冲突：

```bash
make deps
cd backend
DATABASE_URL='mysql+pymysql://app:app@127.0.0.1:3307/ecommerce' \
REDIS_URL='redis://127.0.0.1:6379/0' \
RABBITMQ_URL='amqp://guest:guest@127.0.0.1:5672/' \
python -m uvicorn app.main:app --port 8000
```

整套容器：

```bash
make up
```

- 接口：`http://127.0.0.1:8000`
- Nginx：`http://127.0.0.1:8080`
- 指标：`http://127.0.0.1:8000/metrics`
- RabbitMQ 管理台：`http://127.0.0.1:15672`（guest / guest）

启动时会写入演示商品、满减、限时折扣、优惠券、秒杀和拼团，并把秒杀库存预热进 Redis。

## 小程序

```bash
cd miniapp
npm install
npm run dev:h5
```

H5 开发服务器把 `/api` 代理到 `http://127.0.0.1:8000`。微信端默认请求同一地址，走 Nginx 时改成 `8080`。微信开发者工具打开 `miniapp/`，构建命令是 `npm run dev:weapp`。登录页输入开发码（默认 `demo-user`），同一个码对应同一个 openid。

支付页不调用真实的 `wx.requestPayment`。三个按钮分别演示：回调成功、回调丢失、主动查单补偿。

## 面试时从哪读

`docs/interview/` 按职位描述分成七篇，外加一页 30 分钟白板。每篇都有本仓库落点和五个追问。

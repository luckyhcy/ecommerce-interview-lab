import time

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

registry = CollectorRegistry()

HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "接口耗时",
    ["method", "path"],
    registry=registry,
)
CHECKOUT_STARTED = Counter("checkout_started_total", "下单次数（新建订单）", registry=registry)
ORDERS_PAID = Counter("orders_paid_total", "支付成功的订单数", registry=registry)
PAYMENTS_PREPAY = Counter("payments_prepay_total", "支付预下单次数", registry=registry)
PAYMENTS_SUCCESS = Counter("payments_success_total", "支付回调首次成功次数", registry=registry)
PAYMENT_SUCCESS_RATIO = Gauge("payment_success_ratio", "支付成功次数 / 预下单次数", registry=registry)
CHECKOUT_TO_PAID_RATIO = Gauge("checkout_to_paid_ratio", "支付成功订单 / 新建订单", registry=registry)


def _counter_value(counter: Counter) -> float:
    return float(counter._value.get())


def refresh_ratios() -> None:
    prepay = _counter_value(PAYMENTS_PREPAY)
    success = _counter_value(PAYMENTS_SUCCESS)
    started = _counter_value(CHECKOUT_STARTED)
    paid = _counter_value(ORDERS_PAID)
    PAYMENT_SUCCESS_RATIO.set(success / prepay if prepay else 0)
    CHECKOUT_TO_PAID_RATIO.set(paid / started if started else 0)


def note_checkout() -> None:
    CHECKOUT_STARTED.inc()
    refresh_ratios()


def note_prepay() -> None:
    PAYMENTS_PREPAY.inc()
    refresh_ratios()


def note_paid() -> None:
    ORDERS_PAID.inc()
    PAYMENTS_SUCCESS.inc()
    refresh_ratios()


def render_metrics() -> bytes:
    return generate_latest(registry)


class MetricsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        path = getattr(route, "path", request.url.path)
        HTTP_LATENCY.labels(request.method, path).observe(time.perf_counter() - start)
        return response


def metrics_response() -> Response:
    return Response(render_metrics(), media_type="text/plain; version=0.0.4; charset=utf-8")

"""Outbox 轮询 + RabbitMQ 消费。处理函数幂等，重复投递不会重复记账。"""

import json
import logging
import threading
import time

from app.db import SessionLocal
from app.messaging import TOPICS
from app.redis_client import get_redis
from app.seed import init_and_seed
from app.services.outbox import consume_payload, poll_once

logger = logging.getLogger("ecommerce.worker")


def _poll(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            poll_once()
        except Exception:
            logger.exception("poll failed")
        stop.wait(2)


def _consume(stop: threading.Event) -> None:
    import pika

    while not stop.is_set():
        try:
            from app.config import settings

            params = pika.URLParameters(settings.rabbitmq_url)
            params.socket_timeout = 5
            connection = pika.BlockingConnection(params)
            channel = connection.channel()
            channel.exchange_declare(exchange="ecommerce", exchange_type="topic", durable=True)
            channel.basic_qos(prefetch_count=10)

            def callback(ch, method, _props, body):
                try:
                    data = json.loads(body)
                except json.JSONDecodeError:
                    ch.basic_ack(method.delivery_tag)
                    return
                ok = consume_payload(SessionLocal, get_redis(), data)
                if ok:
                    ch.basic_ack(method.delivery_tag)
                else:
                    ch.basic_nack(method.delivery_tag, requeue=True)

            for topic in TOPICS:
                channel.queue_declare(queue=topic, durable=True)
                channel.queue_bind(exchange="ecommerce", queue=topic, routing_key=topic)
                channel.basic_consume(queue=topic, on_message_callback=callback)
            channel.start_consuming()
        except Exception:
            logger.info("rabbit consumer retry")
            time.sleep(2)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    init_and_seed()
    stop = threading.Event()
    threading.Thread(target=_poll, args=(stop,), daemon=True).start()
    _consume(stop)


if __name__ == "__main__":
    main()

import json
import logging
import os

from app.config import settings

logger = logging.getLogger("ecommerce.mq")
TOPICS = ("order_timeout", "pay_compensate", "seckill_persist", "cart_persist")


def try_publish(topic: str, payload: dict) -> bool:
    if os.environ.get("RABBIT_ENABLED", "1") == "0":
        return False
    try:
        import pika

        params = pika.URLParameters(settings.rabbitmq_url)
        params.socket_timeout = 2
        params.blocked_connection_timeout = 2
        connection = pika.BlockingConnection(params)
        channel = connection.channel()
        channel.exchange_declare(exchange="ecommerce", exchange_type="topic", durable=True)
        body = json.dumps({"topic": topic, **payload}, ensure_ascii=False).encode()
        channel.basic_publish(
            exchange="ecommerce",
            routing_key=topic,
            body=body,
            properties=pika.BasicProperties(delivery_mode=2, content_type="application/json"),
        )
        connection.close()
        return True
    except Exception:
        logger.info("rabbit publish skipped topic=%s", topic)
        return False

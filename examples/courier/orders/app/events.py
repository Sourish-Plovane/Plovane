"""Order events on Kafka: order.created, order.picked_up, order.delivered, order.cancelled."""

import json
import os

from kafka import KafkaProducer

_producer = None


def producer() -> KafkaProducer:
    global _producer
    if _producer is None:
        _producer = KafkaProducer(bootstrap_servers=os.environ.get("KAFKA", "kafka:9092"),
                                  value_serializer=lambda v: json.dumps(v).encode())
    return _producer


def publish(topic: str, payload: dict) -> None:
    producer().send(topic, payload)

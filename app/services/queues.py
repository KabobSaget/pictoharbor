"""Amazon SQS access. Messages carry only a job ID; everything else lives in PostgreSQL."""

import json
from functools import lru_cache
from typing import Any

import boto3

from app.core.config import get_settings

QUEUES = ("analysis", "ingest", "maintenance")


def queue_name(prefix: str, queue: str, *, dead_letter: bool = False) -> str:
    return f"{prefix}-{queue}-dlq" if dead_letter else f"{prefix}-{queue}"


def make_sqs_client(endpoint_url: str | None, region: str) -> Any:
    return boto3.client("sqs", region_name=region, endpoint_url=endpoint_url or None)


class QueueClient:
    def __init__(self, client: Any, prefix: str) -> None:
        self._sqs = client
        self.prefix = prefix
        self._urls: dict[str, str] = {}

    def url(self, queue: str, *, dead_letter: bool = False) -> str:
        name = queue_name(self.prefix, queue, dead_letter=dead_letter)
        if name not in self._urls:
            self._urls[name] = str(self._sqs.get_queue_url(QueueName=name)["QueueUrl"])
        return self._urls[name]

    def send(self, queue: str, body: dict[str, Any], *, dead_letter: bool = False) -> None:
        self._sqs.send_message(QueueUrl=self.url(queue, dead_letter=dead_letter), MessageBody=json.dumps(body))

    def receive(self, queue: str, *, wait_seconds: int, max_messages: int = 1) -> list[dict[str, Any]]:
        response = self._sqs.receive_message(
            QueueUrl=self.url(queue),
            MaxNumberOfMessages=max_messages,
            WaitTimeSeconds=wait_seconds,
            AttributeNames=["ApproximateReceiveCount"],
        )
        messages: list[dict[str, Any]] = response.get("Messages", [])
        return messages

    def delete(self, queue: str, receipt: str) -> None:
        self._sqs.delete_message(QueueUrl=self.url(queue), ReceiptHandle=receipt)

    def hide(self, queue: str, receipt: str, seconds: int) -> None:
        """Keep a message invisible for `seconds` (used for retry delays and while working)."""
        self._sqs.change_message_visibility(
            QueueUrl=self.url(queue), ReceiptHandle=receipt, VisibilityTimeout=max(0, min(seconds, 43_200))
        )

    def depth(self, queue: str, *, dead_letter: bool = False) -> int:
        attrs = self._sqs.get_queue_attributes(
            QueueUrl=self.url(queue, dead_letter=dead_letter), AttributeNames=["ApproximateNumberOfMessages"]
        )["Attributes"]
        return int(attrs.get("ApproximateNumberOfMessages", 0))

    def total_depth(self, queue: str) -> int:
        """Messages waiting, being worked on, or hidden until a retry. 0 means the queue is truly empty."""
        names = [
            "ApproximateNumberOfMessages",
            "ApproximateNumberOfMessagesNotVisible",
            "ApproximateNumberOfMessagesDelayed",
        ]
        attrs = self._sqs.get_queue_attributes(QueueUrl=self.url(queue), AttributeNames=names)["Attributes"]
        return sum(int(attrs.get(name, 0)) for name in names)


@lru_cache
def get_queue_client() -> QueueClient:
    settings = get_settings()
    return QueueClient(make_sqs_client(settings.sqs_endpoint_url, settings.aws_region), settings.queue_prefix)

"""The SQS queue rules PictoHarbor relies on, in one place.

Applied to the local emulator by scripts/configure_local_aws.py; Phase 5 writes the same
rules in Terraform. Each work queue has its own dead-letter queue.
"""

import json
from typing import Any

from app.services.queues import QUEUES, queue_name

VISIBILITY_TIMEOUT = 300  # matches the job lease; renewed while a worker is busy
LONG_POLL_SECONDS = 20
MESSAGE_RETENTION = 4 * 24 * 3600
DEAD_LETTER_RETENTION = 14 * 24 * 3600
# SQS moves a message to the dead-letter queue after this many receives. It is set above the
# app's own attempt limit so normal failures are handled by the app; this catches crash loops.
MAX_RECEIVE_COUNT = 5


def queue_attributes(dlq_arn: str) -> dict[str, str]:
    return {
        "VisibilityTimeout": str(VISIBILITY_TIMEOUT),
        "ReceiveMessageWaitTimeSeconds": str(LONG_POLL_SECONDS),
        "MessageRetentionPeriod": str(MESSAGE_RETENTION),
        "SqsManagedSseEnabled": "true",
        "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": MAX_RECEIVE_COUNT}),
    }


def configure_queues(client: Any, prefix: str) -> dict[str, str]:
    urls = {}
    for queue in QUEUES:
        dlq_url = client.create_queue(
            QueueName=queue_name(prefix, queue, dead_letter=True),
            Attributes={"MessageRetentionPeriod": str(DEAD_LETTER_RETENTION), "SqsManagedSseEnabled": "true"},
        )["QueueUrl"]
        dlq_arn = client.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        urls[queue] = client.create_queue(QueueName=queue_name(prefix, queue), Attributes=queue_attributes(dlq_arn))[
            "QueueUrl"
        ]
    return urls


def worker_access_policy(region: str, account: str, prefix: str, model_id: str) -> dict[str, Any]:
    """Least-privilege IAM policy for the worker role (attached in Phase 5)."""
    queue_arn = f"arn:aws:sqs:{region}:{account}:{prefix}-*"
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "ConsumeJobs",
                "Effect": "Allow",
                "Action": [
                    "sqs:ReceiveMessage",
                    "sqs:DeleteMessage",
                    "sqs:ChangeMessageVisibility",
                    "sqs:GetQueueUrl",
                    "sqs:GetQueueAttributes",
                    "sqs:SendMessage",
                ],
                "Resource": queue_arn,
            },
            {
                "Sid": "AnalyzeImages",
                "Effect": "Allow",
                "Action": ["bedrock:InvokeModel"],
                "Resource": [
                    f"arn:aws:bedrock:{region}:{account}:inference-profile/{model_id}",
                    "arn:aws:bedrock:*::foundation-model/amazon.nova-lite-v1:0",
                ],
            },
        ],
    }


def api_queue_policy(region: str, account: str, prefix: str) -> dict[str, Any]:
    """The API only publishes jobs (from the outbox) and reads queue depth for the admin summary."""
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "PublishJobs",
                "Effect": "Allow",
                "Action": ["sqs:SendMessage", "sqs:GetQueueUrl", "sqs:GetQueueAttributes"],
                "Resource": f"arn:aws:sqs:{region}:{account}:{prefix}-*",
            }
        ],
    }

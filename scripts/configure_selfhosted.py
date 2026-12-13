"""Check and configure the self-hosted services PictoHarbor depends on.

Run inside the API container on the family server (deploy/selfhost/setup.sh does this):

    python -m scripts.configure_selfhosted

It applies CORS and the abandoned-upload rule to the Garage bucket, confirms every queue and
dead-letter queue exists in ElasticMQ, and confirms the Ollama model has been downloaded.
It refuses to run against real AWS (empty endpoint addresses).
"""

import sys

import httpx

from app.core.config import Settings, get_settings
from app.services.queues import QUEUES, make_sqs_client, queue_name
from app.services.s3_setup import configure_compatible_bucket
from app.services.storage import make_client


def check_queues(settings: Settings) -> list[str]:
    client = make_sqs_client(settings.sqs_endpoint_url, settings.aws_region)
    missing = []
    for queue in QUEUES:
        for dead_letter in (False, True):
            name = queue_name(settings.queue_prefix, queue, dead_letter=dead_letter)
            try:
                client.get_queue_url(QueueName=name)
            except Exception:  # noqa: BLE001 - reported below
                missing.append(name)
    return missing


def check_ollama(settings: Settings) -> str | None:
    """Returns a problem description, or None when the model is ready."""
    try:
        response = httpx.get(settings.ollama_url.rstrip("/") + "/api/tags", timeout=10)
        response.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        return f"Ollama not reachable at {settings.ollama_url} ({type(exc).__name__})"
    names = {m.get("name", "") for m in response.json().get("models", [])}
    wanted = settings.ollama_model if ":" in settings.ollama_model else settings.ollama_model + ":latest"
    if wanted not in names:
        model = settings.ollama_model
        return f"Model {model} not downloaded. Run: docker compose exec ollama ollama pull {model}"
    return None


def main() -> int:
    settings = get_settings()
    if not settings.s3_endpoint_url or not settings.sqs_endpoint_url:
        print("Refusing to run: S3_ENDPOINT_URL or SQS_ENDPOINT_URL is empty, which means real AWS.", file=sys.stderr)
        return 1
    problems = []
    configure_compatible_bucket(
        make_client(settings.s3_endpoint_url, settings.aws_region),
        settings.s3_bucket,
        allowed_origins=settings.cors_origins,
        abandoned_upload_days=settings.abandoned_upload_days,
    )
    print(f"OK  storage: bucket {settings.s3_bucket} (CORS for {', '.join(settings.cors_origins)})")
    missing = check_queues(settings)
    if missing:
        problems.append("Missing queues: " + ", ".join(missing) + " (check deploy/selfhost/elasticmq.conf)")
    else:
        print(f"OK  queues: {settings.queue_prefix}-* and dead-letter queues")
    if settings.ai_provider == "ollama":
        issue = check_ollama(settings)
        if issue:
            problems.append(issue)
        else:
            print(f"OK  AI: Ollama model {settings.ollama_model}")
    for problem in problems:
        print("FIX " + problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

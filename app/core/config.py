"""Application settings, loaded from environment variables (and `.env` locally)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # local | test | staging | production
    environment: str = "local"

    database_url: str = "postgresql+psycopg://pictoharbor:pictoharbor@localhost:5432/pictoharbor"

    # Private photo storage (Amazon S3). Locally, S3_ENDPOINT_URL points at the moto emulator.
    aws_region: str = "us-west-2"
    s3_bucket: str = "pictoharbor-local"
    s3_endpoint_url: str = ""  # empty = real AWS
    s3_public_endpoint_url: str = ""  # address browsers use for upload/view links (local only)
    upload_part_size: int = 8 * 1024 * 1024
    upload_url_ttl_seconds: int = 900  # 15 minutes
    view_url_ttl_seconds: int = 300  # 5 minutes
    upload_session_hours: int = 24
    deleted_version_retention_days: int = 30
    abandoned_upload_days: int = 3

    # Amazon Cognito (managed identity provider). IDs are identifiers, not secrets.
    cognito_region: str = "us-west-2"
    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""
    cognito_admin_group: str = "pictoharbor-admins"

    family_library_name: str = "The Snow Globe"

    # Comma-separated list of browser origins allowed to call the API.
    cors_allowed_origins: str = "http://localhost:5173"

    # Background jobs (Amazon SQS). Locally, SQS_ENDPOINT_URL points at the moto emulator.
    sqs_endpoint_url: str = ""  # empty = real AWS
    queue_prefix: str = "pictoharbor-local"
    job_max_attempts: int = 3
    job_retry_delays_seconds: str = "30,120"  # wait before attempt 2, attempt 3
    job_lease_seconds: int = 300  # a worker's claim on a job; renewed while it works
    job_heartbeat_seconds: int = 60
    outbox_sweep_seconds: int = 30

    # none | bedrock | openai. Bedrock (Amazon Nova Lite) is the default in AWS.
    ai_provider: str = "none"
    bedrock_model_id: str = "us.amazon.nova-lite-v1:0"
    openai_api_key: str = ""
    openai_vision_model: str = "gpt-4.1-mini"

    max_upload_bytes: int = 100 * 1024 * 1024
    max_files_per_batch: int = 100

    @property
    def cognito_configured(self) -> bool:
        return bool(self.cognito_user_pool_id and self.cognito_app_client_id)

    @property
    def cognito_issuer(self) -> str:
        return f"https://cognito-idp.{self.cognito_region}.amazonaws.com/{self.cognito_user_pool_id}"

    @property
    def retry_delays(self) -> list[int]:
        return [int(x) for x in self.job_retry_delays_seconds.split(",") if x.strip()]

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    @property
    def is_deployed(self) -> bool:
        return self.environment in {"staging", "production"}


@lru_cache
def get_settings() -> Settings:
    return Settings()

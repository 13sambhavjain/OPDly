"""Settings, from environment variables. In local development they come from the
repo's .env file, the same one the main backend reads."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    # Where the main backend is, and the token that proves who is asking.
    opdly_backend_url: str = "http://localhost:8000"
    extraction_service_token: str = ""
    # The SQS queue jobs arrive on. Empty: the service runs, and takes no jobs.
    extraction_queue: str = ""
    # Locally, the address of moto, which stands in for AWS (D-0007). Empty in production.
    opdly_aws_endpoint_url: str = ""
    opdly_aws_region: str = "ap-south-1"
    # Which provider reads the jobs (see providers/).
    extraction_provider: str = "rules"
    # A job that fails this many times is answered as failed, and not tried again.
    extraction_max_tries: int = 3
    # How long one request to the queue waits for a job. Short, so stopping is quick.
    extraction_wait_seconds: int = 5
    # The largest file the service will fetch.
    extraction_max_bytes: int = 12 * 1024 * 1024

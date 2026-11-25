"""Where scan files are kept: one S3 bucket (D-0017).

The browser sends a file straight to S3 and fetches it straight from S3, with a
link signed here that works for a few minutes. So a file never passes through
this backend, and the bucket itself stays private.
"""

from urllib.parse import urlsplit, urlunsplit

from django.conf import settings

from config import aws


class StorageError(Exception):
    """The bucket can't be reached, or isn't set up."""


def available() -> bool:
    return bool(settings.SCANS_BUCKET)


def _for_browser(url: str) -> str:
    """The link as the browser uses it. Locally, a path on the web dev server that
    forwards to the stand-in for S3; in production, the S3 link as it is."""
    base = settings.S3_BROWSER_URL
    if not base:
        return url
    parts = urlsplit(url)
    return base.rstrip("/") + urlunsplit(("", "", parts.path, parts.query, ""))


def upload_link(key: str, content_type: str, size: int) -> str:
    """A link the browser can PUT this one file to. The type and the size are part
    of what is signed, so S3 refuses anything else."""
    url = aws.client("s3").generate_presigned_url(
        "put_object",
        Params={
            "Bucket": settings.SCANS_BUCKET,
            "Key": key,
            "ContentType": content_type,
            "ContentLength": size,
        },
        ExpiresIn=settings.SCAN_LINK_SECONDS,
    )
    return _for_browser(url)


def view_link(key: str, filename: str, content_type: str, for_browser: bool = True) -> str:
    """A link to read the file. `for_browser=False` gives the extraction service
    the address as this backend sees it."""
    url = aws.client("s3").generate_presigned_url(
        "get_object",
        Params={
            "Bucket": settings.SCANS_BUCKET,
            "Key": key,
            "ResponseContentType": content_type,
            # Shown in the browser, and saved under its own name.
            "ResponseContentDisposition": f'inline; filename="{_safe(filename)}"',
        },
        ExpiresIn=settings.SCAN_LINK_SECONDS,
    )
    return _for_browser(url) if for_browser else url


def _safe(filename: str) -> str:
    return "".join(c if c.isalnum() or c in " ._-()" else "_" for c in filename)[:120] or "scan"


def stored_size(key: str) -> int | None:
    """The size of the file in the bucket, or None when it isn't there."""
    try:
        head = aws.client("s3").head_object(Bucket=settings.SCANS_BUCKET, Key=key)
    except aws.ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            return None
        raise StorageError(str(exc)) from exc
    except aws.BotoCoreError as exc:
        raise StorageError(str(exc)) from exc
    return head["ContentLength"]


def delete(key: str) -> None:
    try:
        aws.client("s3").delete_object(Bucket=settings.SCANS_BUCKET, Key=key)
    except aws.AwsError as exc:
        raise StorageError(str(exc)) from exc

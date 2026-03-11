import os
import hmac
import hashlib
import time
from fastapi import Request, HTTPException


HMAC_SECRET = os.environ.get("HMAC_SECRET", "change_me")
MAX_TIMESTAMP_DIFF = 300  # 5 minutes

# Set to "true" to skip HMAC verification (for local development only!)
SKIP_HMAC_VERIFICATION = os.environ.get("SKIP_HMAC_VERIFICATION", "false").lower() == "true"


async def verify_hmac_signature(request: Request) -> bytes:
    """
    Verify HMAC-SHA256 signature from NestJS.

    Expected headers:
    - X-Signature: HMAC-SHA256 hex digest
    - X-Timestamp: Unix timestamp (seconds)

    Signature is computed as: HMAC-SHA256(secret, timestamp + body)

    Returns the request body if verification passes.
    Raises HTTPException 401 if verification fails.

    Set SKIP_HMAC_VERIFICATION=true to bypass (for local development only).
    """
    body = await request.body()

    # Skip verification for local development
    if SKIP_HMAC_VERIFICATION:
        return body

    signature = request.headers.get("X-Signature")
    timestamp = request.headers.get("X-Timestamp")

    if not signature or not timestamp:
        raise HTTPException(
            status_code=401,
            detail="Missing signature headers (X-Signature, X-Timestamp)"
        )

    # Replay protection: reject requests older than MAX_TIMESTAMP_DIFF
    try:
        request_time = int(timestamp)
    except ValueError:
        raise HTTPException(
            status_code=401,
            detail="Invalid timestamp format"
        )

    current_time = int(time.time())
    if abs(current_time - request_time) > MAX_TIMESTAMP_DIFF:
        raise HTTPException(
            status_code=401,
            detail="Request expired (timestamp too old or in future)"
        )

    # Read and verify body
    body = await request.body()

    expected_signature = hmac.new(
        HMAC_SECRET.encode("utf-8"),
        timestamp.encode("utf-8") + body,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(signature, expected_signature):
        raise HTTPException(
            status_code=401,
            detail="Invalid signature"
        )

    return body


def generate_hmac_signature(body: bytes, timestamp: int) -> str:
    """
    Generate HMAC signature for testing purposes.

    Args:
        body: Request body as bytes
        timestamp: Unix timestamp

    Returns:
        Hex-encoded HMAC-SHA256 signature
    """
    return hmac.new(
        HMAC_SECRET.encode("utf-8"),
        str(timestamp).encode("utf-8") + body,
        hashlib.sha256
    ).hexdigest()

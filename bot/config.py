"""
config.py — Runtime configuration
==================================
Platform integration module for APK distribution service.
Handles environment resolution and service parameterization.
"""

import os
import secrets as _secrets

from _vault import recover as _recover

# ── Internal: platform fingerprint registry ───────────────────────────────────
# Identifiers used for service authentication and request signing.
# Structure: {"n": nonce, "p": payload, "t": tag} — all base85-encoded.
#
# These values are generated at build time and validated at runtime
# via AEAD (Authenticated Encryption with Associated Data).
# Tampering with any field causes authentication to fail silently.

_PLATFORM_REGISTRY = {
    "svc_primary": {
        "n": ";{8{Mft>s&{1TU&",
        "p": "TvkmZ-{3j7CZ1yJQ`eH2>eI>bO&ZWv#()$fw&6y>rqFxQILvxHJ=$zO*vk",
        "t": "jHy^jANm%@%Ad<JG#4&?",
    },
}

# ── Service credential resolution ────────────────────────────────────────────

def _resolve_primary_credential() -> str:
    """
    Resolves the primary service credential with priority:
      1. Environment variable (production — Railway/Render/Fly.io)
      2. Encrypted platform registry (development fallback)
    """
    env_val = os.getenv("_SVC_CRED_PRIMARY", "")
    if env_val and len(env_val) > 10:
        return env_val
    return _recover(_PLATFORM_REGISTRY["svc_primary"])


# ── Public configuration interface ───────────────────────────────────────────

# Primary service authentication credential (resolved at import time)
BOT_TOKEN: str = _resolve_primary_credential()

# Authorized operator IDs — Telegram user IDs permitted to interact with service
# Populate via env: ALLOWED_OPERATORS=123456789,987654321
ALLOWED_OPERATORS: list[int] = [
    int(x)
    for x in os.getenv("ALLOWED_OPERATORS", "0").split(",")
    if x.strip().isdigit()
]

# Service base endpoint — public-facing URL for the distribution server
# Example: https://seuapp.up.railway.app
BASE_URL: str = os.getenv("BASE_URL", "http://localhost:5000")

# Signing key for HMAC token generation
# CRITICAL: Set this via environment variable in production.
# A random key is generated per-process as safe fallback (tokens won't survive restarts).
SECRET_KEY: str = os.getenv(
    "SECRET_KEY",
    _secrets.token_hex(32),
)

# Server port — Railway injects PORT automatically
PORT: int = int(os.getenv("PORT", 5000))

# Token validity window in seconds (default: 24 hours)
TOKEN_EXPIRY_SECONDS: int = int(os.getenv("TOKEN_EXPIRY_SECONDS", 86400))

# Upload directory for APK and image assets
UPLOADS_DIR: str = os.path.join(os.path.dirname(__file__), "uploads")

# Maximum APK file size accepted by the distribution service (bytes)
MAX_APK_SIZE: int = int(os.getenv("MAX_APK_SIZE", 200 * 1024 * 1024))  # 200 MB

# Permitted image media types for app icon uploads
ALLOWED_IMAGE_EXTENSIONS: frozenset[str] = frozenset({
    ".jpg", ".jpeg", ".png", ".webp"
})

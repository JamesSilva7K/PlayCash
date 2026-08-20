"""
token_engine.py — Motor de tokens HMAC stateless
=================================================
Sem banco de dados. O token carrega tudo dentro dele:
  - ID do APK (filename UUID)
  - Nome do app
  - Filename da imagem
  - Timestamp de criação
  - Timestamp de expiração (criação + 24h)
  - Assinatura HMAC-SHA256

Estrutura do token:
  {payload_base64url}.{signature_base64url}

Payload JSON:
  {
    "apk":  "uuid-filename.apk",
    "img":  "uuid-filename.jpg",
    "app":  "Nome do App",
    "iat":  1234567890,   ← issued at
    "exp":  1234654290    ← expiry (iat + 86400)
  }
"""

import base64
import hashlib
import hmac
import json
import time
from typing import Optional

from config import SECRET_KEY, TOKEN_EXPIRY_SECONDS


# ──────────────────────────────────────────────
#  Helpers de encoding
# ──────────────────────────────────────────────

def _b64url_encode(data: bytes) -> str:
    """Base64 URL-safe sem padding."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(s: str) -> bytes:
    """Base64 URL-safe com padding automático."""
    padding = 4 - len(s) % 4
    if padding != 4:
        s += "=" * padding
    return base64.urlsafe_b64decode(s)


# ──────────────────────────────────────────────
#  Geração de token
# ──────────────────────────────────────────────

def generate_token(apk_filename: str, img_filename: str, app_name: str) -> str:
    """
    Gera um token HMAC assinado válido por TOKEN_EXPIRY_SECONDS.

    Retorna:
        str — token no formato  payload_b64.signature_b64
    """
    now = int(time.time())
    payload = {
        "apk": apk_filename,
        "img": img_filename,
        "app": app_name,
        "iat": now,
        "exp": now + TOKEN_EXPIRY_SECONDS,
    }

    payload_json  = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    payload_b64   = _b64url_encode(payload_json.encode("utf-8"))

    # Assina o payload_b64 (não o JSON raw) para evitar ambiguidade
    sig = hmac.new(
        SECRET_KEY.encode("utf-8"),
        payload_b64.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    sig_b64 = _b64url_encode(sig)

    return f"{payload_b64}.{sig_b64}"


# ──────────────────────────────────────────────
#  Validação de token
# ──────────────────────────────────────────────

class TokenError(Exception):
    """Erro de validação de token."""
    pass


def validate_token(token: str) -> dict:
    """
    Valida assinatura HMAC e expiração do token.

    Retorna:
        dict com payload decodificado se válido.

    Lança:
        TokenError com mensagem de erro se inválido.
    """
    # 1. Estrutura básica
    parts = token.split(".")
    if len(parts) != 2:
        raise TokenError("Estrutura de token inválida")

    payload_b64, sig_b64 = parts

    # 2. Verificar assinatura (constant-time compare)
    expected_sig = hmac.new(
        SECRET_KEY.encode("utf-8"),
        payload_b64.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    expected_b64 = _b64url_encode(expected_sig)

    if not hmac.compare_digest(sig_b64, expected_b64):
        raise TokenError("Assinatura inválida")

    # 3. Decodificar payload
    try:
        payload_bytes = _b64url_decode(payload_b64)
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        raise TokenError("Payload corrompido")

    # 4. Verificar expiração
    if int(time.time()) > payload.get("exp", 0):
        raise TokenError("Link expirado")

    # 5. Campos obrigatórios
    for field in ("apk", "img", "app", "exp"):
        if field not in payload:
            raise TokenError(f"Campo obrigatório ausente: {field}")

    return payload


# ──────────────────────────────────────────────
#  Gerador de URL completa
# ──────────────────────────────────────────────

def build_lead_url(base_url: str, token: str) -> str:
    """
    Monta a URL completa para enviar ao lead.

    Ex: https://seuapp.up.railway.app/d/payload.signature
    """
    return f"{base_url.rstrip('/')}/d/{token}"


def get_apk_download_url(base_url: str, token: str) -> str:
    """
    URL do endpoint de download do APK (usada pelo botão Instalar).
    """
    return f"{base_url.rstrip('/')}/apk/{token}"


# ──────────────────────────────────────────────
#  Time helper
# ──────────────────────────────────────────────

def seconds_until_expiry(payload: dict) -> int:
    """Retorna segundos restantes até expiração."""
    return max(0, payload["exp"] - int(time.time()))


def format_expiry(payload: dict) -> str:
    """Retorna string legível do tempo restante."""
    secs = seconds_until_expiry(payload)
    if secs <= 0:
        return "Expirado"
    h, rem = divmod(secs, 3600)
    m, _ = divmod(rem, 60)
    return f"{h}h {m}min restantes"

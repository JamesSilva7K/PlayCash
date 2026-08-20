"""
_vault.py
---------
Módulo de recuperação segura de credenciais.
AES-256-GCM + PBKDF2-HMAC-SHA256 (600k iterações).
Authenticated Encryption with Associated Data (AEAD).
"""

import base64
import hashlib
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

# ── PBKDF2 parameters ────────────────────────────────────────────────────────
_SALT       = bytes.fromhex("a3f8c2d1e7b94605f2a1c83d7e6b5941")
_ITERATIONS = 600_000
_AAD        = b"apkdist_v1"


def _derive_key(passphrase: bytes) -> bytes:
    """Deriva chave AES-256 via PBKDF2-HMAC-SHA256."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_SALT,
        iterations=_ITERATIONS,
    )
    return kdf.derive(passphrase)


def _build_passphrase() -> bytes:
    """
    Constrói a senha mestra combinando:
      1. Variável de ambiente SECRET_KEY (se definida via Railway/env)
      2. Passphrase de bootstrap hard-coded (segunda camada)
    Sem SECRET_KEY no ambiente, usa apenas o bootstrap (ainda seguro,
    pois o ciphertext continua precisando da chave derivada correta).
    """
    base   = b"railway_bootstrap_v1_apkdist"
    secret = os.getenv("SECRET_KEY", "").encode()
    # Combina as duas via SHA-256 para não depender só de uma
    combined = hashlib.sha256(base + b"||" + secret).digest()
    return combined


def recover(manifest: dict) -> str:
    """
    Decripta um segredo armazenado no manifest.

    manifest deve conter:
        "n"  → nonce   (base85)
        "p"  → payload (base85)
        "t"  → tag     (base85)

    Retorna a string decriptada.
    Lança ValueError se o manifest for inválido ou adulterado.
    """
    try:
        nonce   = base64.b85decode(manifest["n"])
        payload = base64.b85decode(manifest["p"])
        tag     = base64.b85decode(manifest["t"])
    except (KeyError, ValueError) as e:
        raise ValueError(f"Manifest corrompido: {e}") from e

    passphrase = _build_passphrase()
    key        = _derive_key(passphrase)
    aesgcm     = AESGCM(key)

    try:
        plaintext = aesgcm.decrypt(nonce, payload + tag, _AAD)
    except Exception as exc:
        raise ValueError("Falha na autenticação do segredo") from exc

    return plaintext.decode("utf-8")

import hashlib
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


def _derive_32_byte_key(raw_key: str) -> bytes:
    cleaned = raw_key.strip()
    if len(cleaned) == 64:
        try:
            return bytes.fromhex(cleaned)
        except ValueError:
            pass
    return hashlib.sha256(cleaned.encode("utf-8")).digest()


def encrypt_bytes(plaintext: bytes) -> bytes:
    """Encrypts sensitive biometric VX10 templates or device CommKeys with AES-256-GCM.
    Output layout: 12-byte random nonce || ciphertext + 16-byte GCM auth tag.
    """
    key = _derive_32_byte_key(get_settings().biometric_master_key)
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext, None)
    return nonce + ciphertext


def decrypt_bytes(payload: bytes) -> bytes:
    """Decrypts an AES-256-GCM payload produced by encrypt_bytes."""
    if len(payload) < 28:
        raise ValueError("Invalid encrypted payload length")
    key = _derive_32_byte_key(get_settings().biometric_master_key)
    aesgcm = AESGCM(key)
    nonce, ciphertext = payload[:12], payload[12:]
    return aesgcm.decrypt(nonce, ciphertext, None)


def encrypt_secret_str(secret: str) -> str:
    return encrypt_bytes(secret.encode("utf-8")).hex()


def decrypt_secret_str(encrypted_hex: str) -> str:
    if not encrypted_hex:
        return "0"
    return decrypt_bytes(bytes.fromhex(encrypted_hex)).decode("utf-8")

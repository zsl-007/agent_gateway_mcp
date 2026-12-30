import base64
import hashlib
import hmac
import ipaddress
import socket
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from fastapi import HTTPException

from app.config import get_settings


def _fernet() -> Fernet:
    digest = hashlib.sha256(get_settings().app_secret_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_webhook_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_webhook_secret(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")


def validate_webhook_url(url: str, *, resolve_dns: bool = False) -> None:
    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise HTTPException(status_code=422, detail="Webhook URL must use HTTPS")
    if parsed.username or parsed.password or parsed.fragment:
        raise HTTPException(status_code=422, detail="Webhook URL must not contain credentials or fragments")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal")):
        raise HTTPException(status_code=422, detail="Webhook host is not publicly routable")

    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not literal.is_global:
            raise HTTPException(status_code=422, detail="Webhook IP address must be globally routable")
        return

    if resolve_dns:
        try:
            addresses = {
                ipaddress.ip_address(item[4][0])
                for item in socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
            }
        except OSError as exc:
            raise ValueError("Webhook host DNS resolution failed") from exc
        if not addresses or any(not address.is_global for address in addresses):
            raise ValueError("Webhook host resolves to a non-public IP address")


def sign_webhook(secret: str, timestamp: str, body: bytes) -> str:
    signed = timestamp.encode("ascii") + b"." + body
    digest = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return "v1=" + digest


def verify_webhook_signature(secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    expected = sign_webhook(secret, timestamp, body)
    return hmac.compare_digest(expected, signature)

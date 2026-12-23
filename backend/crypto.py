from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
from pathlib import Path

from .config import settings

logger = logging.getLogger(__name__)

TEXT_ENC_PREFIX = "enc:v1:"
BYTES_ENC_MAGIC = b"LLMENC01"
_NONCE_SIZE = 12
_KEY_DERIVE_SALT = b"lust-love-master-at-rest-v1-salt"

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - graceful fallback until pip install cryptography
    AESGCM = None  # type: ignore[assignment]


def _parse_key_material(raw_key: str) -> bytes:
    """Преобразует строку ключа (hex / base64 / passphrase) в 32-байтовый ключ AES-256."""
    cleaned = raw_key.strip()
    if len(cleaned) == 64:
        try:
            b = bytes.fromhex(cleaned)
            if len(b) == 32:
                return b
        except ValueError:
            pass
    try:
        padded = cleaned + "=" * (-len(cleaned) % 4)
        b = base64.urlsafe_b64decode(padded.encode("ascii"))
        if len(b) == 32:
            return b
    except Exception:
        pass
    return hashlib.scrypt(
        cleaned.encode("utf-8"),
        salt=_KEY_DERIVE_SALT,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )


class DataCrypto:
    """Шифрование данных на диске (AES-256-GCM) с полной обратной совместимостью."""

    def __init__(self) -> None:
        self._aesgcm: AESGCM | None = None
        self._warned_missing_pkg = False
        self._key_file_path: Path = settings.db_path.parent / ".encryption_key"
        self._initialized = False

    def _ensure_init(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        if not settings.encrypt_data_at_rest:
            return
        if AESGCM is None:
            if not self._warned_missing_pkg:
                self._warned_missing_pkg = True
                logger.warning(
                    "[security] Пакет 'cryptography' не установлен — шифрование на диске временно отключено. "
                    "Установите его командой: pip install cryptography"
                )
            return

        key_bytes = self._load_or_create_key()
        self._aesgcm = AESGCM(key_bytes)

    def _load_or_create_key(self) -> bytes:
        env_key = os.getenv("DATA_ENCRYPTION_KEY", settings.data_encryption_key).strip()
        if env_key:
            return _parse_key_material(env_key)

        key_path = self._key_file_path
        if key_path.exists():
            stored = key_path.read_text(encoding="utf-8").strip()
            if stored:
                return _parse_key_material(stored)

        key_path.parent.mkdir(parents=True, exist_ok=True)
        raw_key = secrets.token_bytes(32)
        b64_key = base64.urlsafe_b64encode(raw_key).decode("ascii")
        key_path.write_text(b64_key + "\n", encoding="utf-8")
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
        logger.info("[security] Создан локальный мастер-ключ шифрования AES-256-GCM: %s", key_path)
        return raw_key

    @property
    def enabled(self) -> bool:
        self._ensure_init()
        return self._aesgcm is not None

    @property
    def key_file_path(self) -> Path:
        return self._key_file_path

    def is_encrypted_text(self, value: str | None) -> bool:
        return isinstance(value, str) and value.startswith(TEXT_ENC_PREFIX)

    def is_encrypted_bytes(self, raw: bytes | None) -> bool:
        return isinstance(raw, (bytes, bytearray)) and bytes(raw).startswith(BYTES_ENC_MAGIC)

    def encrypt_text(self, value: str | None) -> str:
        if not value:
            return "" if value is None else value
        if value.startswith(TEXT_ENC_PREFIX):
            return value
        self._ensure_init()
        if self._aesgcm is None:
            return value
        nonce = secrets.token_bytes(_NONCE_SIZE)
        ct = self._aesgcm.encrypt(nonce, value.encode("utf-8"), None)
        token = base64.urlsafe_b64encode(nonce + ct).decode("ascii")
        return f"{TEXT_ENC_PREFIX}{token}"

    def decrypt_text(self, value: str | None) -> str:
        if not value:
            return "" if value is None else value
        if not value.startswith(TEXT_ENC_PREFIX):
            return value
        self._ensure_init()
        if self._aesgcm is None:
            logger.warning("[security] Обнаружены зашифрованные данные, но пакет cryptography не установлен.")
            return "[Зашифровано — установите пакет cryptography]"
        try:
            token = value[len(TEXT_ENC_PREFIX) :]
            raw = base64.urlsafe_b64decode(token.encode("ascii"))
            nonce, ct = raw[:_NONCE_SIZE], raw[_NONCE_SIZE:]
            pt = self._aesgcm.decrypt(nonce, ct, None)
            return pt.decode("utf-8")
        except Exception as exc:
            logger.error("[security] Ошибка расшифровки текста (проверьте ключ шифрования): %s", exc)
            return "[Ошибка расшифровки — неверный ключ шифрования]"

    def encrypt_bytes(self, raw: bytes) -> bytes:
        if not raw or raw.startswith(BYTES_ENC_MAGIC):
            return raw
        self._ensure_init()
        if self._aesgcm is None:
            return raw
        nonce = secrets.token_bytes(_NONCE_SIZE)
        ct = self._aesgcm.encrypt(nonce, raw, None)
        return BYTES_ENC_MAGIC + nonce + ct

    def decrypt_bytes(self, raw: bytes) -> bytes:
        if not raw or not raw.startswith(BYTES_ENC_MAGIC):
            return raw
        self._ensure_init()
        if self._aesgcm is None:
            raise RuntimeError("Файл зашифрован, но пакет cryptography не установлен.")
        body = raw[len(BYTES_ENC_MAGIC) :]
        nonce, ct = body[:_NONCE_SIZE], body[_NONCE_SIZE:]
        return self._aesgcm.decrypt(nonce, ct, None)


data_crypto = DataCrypto()


def encrypt_text(value: str | None) -> str:
    return data_crypto.encrypt_text(value)


def decrypt_text(value: str | None) -> str:
    return data_crypto.decrypt_text(value)


def encrypt_bytes(raw: bytes) -> bytes:
    return data_crypto.encrypt_bytes(raw)


def decrypt_bytes(raw: bytes) -> bytes:
    return data_crypto.decrypt_bytes(raw)


def write_encrypted_file(path: Path, raw: bytes) -> int:
    """Шифрует байты (AES-256-GCM) и сохраняет файл на диск. Возвращает размер исходных данных."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = data_crypto.encrypt_bytes(raw)
    path.write_bytes(payload)
    return len(raw)


def read_decrypted_file(path: Path) -> bytes:
    """Читает файл с диска и прозрачно расшифровывает (поддерживает и старые открытые файлы)."""
    raw = path.read_bytes()
    return data_crypto.decrypt_bytes(raw)


def encrypt_existing_images(images_root: Path) -> tuple[int, int]:
    """Шифрует на месте все незашифрованные изображения в data/generated_images/."""
    if not data_crypto.enabled or not images_root.exists():
        return (0, 0)
    encrypted_now = 0
    already_encrypted = 0
    exts = {".png", ".jpg", ".jpeg", ".webp"}
    for p in images_root.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in exts:
            continue
        raw = p.read_bytes()
        if not raw:
            continue
        if data_crypto.is_encrypted_bytes(raw):
            already_encrypted += 1
            continue
        p.write_bytes(data_crypto.encrypt_bytes(raw))
        encrypted_now += 1
    return (encrypted_now, already_encrypted)

"""Одноразовая утилита шифрования существующих данных на диске (AES-256-GCM).

Запуск из корня проекта:
    python scripts/encrypt_existing_data.py
    python scripts/encrypt_existing_data.py --clean-comfy

Скрипт идемпотентен: уже зашифрованные записи и файлы пропускаются.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.config import settings
from backend.crypto import data_crypto, encrypt_existing_images
from backend.database import ChatDatabase


def clean_comfy_dirs(project_root: Path) -> int:
    removed = 0
    exts = {".png", ".jpg", ".jpeg", ".webp"}
    for rel in ("comfyui/output", "comfyui/temp"):
        d = project_root / rel
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            if p.is_file() and p.suffix.lower() in exts:
                try:
                    p.unlink(missing_ok=True)
                    removed += 1
                except Exception:
                    pass
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Зашифровать существующие чаты, сообщения, снимки и изображения (AES-256-GCM)."
    )
    parser.add_argument(
        "--clean-comfy",
        action="store_true",
        help="Также удалить старые незашифрованные изображения из comfyui/output и comfyui/temp.",
    )
    args = parser.parse_args()

    if not data_crypto.enabled:
        print(
            "[ОШИБКА] Шифрование неактивно. Убедитесь, что установлен пакет 'cryptography' "
            "(pip install cryptography) и ENCRYPT_DATA_AT_REST не задан как false."
        )
        return 1

    db = ChatDatabase(settings.db_path)
    db_stats = db.migrate_encrypt_all()
    images_root = settings.db_path.parent / "generated_images"
    enc_imgs, already_imgs = encrypt_existing_images(images_root)

    print("Миграция шифрования AES-256-GCM завершена:")
    print(f"  - Чаты зашифрованы:        {db_stats['chats']}")
    print(f"  - Сообщения зашифрованы:   {db_stats['messages']}")
    print(f"  - Снимки историй:          {db_stats['snapshots']}")
    print(f"  - Изображения зашифрованы: {enc_imgs} (уже были зашифрованы: {already_imgs})")
    print(f"  - Мастер-ключ:             {data_crypto.key_file_path} (или DATA_ENCRYPTION_KEY в .env)")

    if args.clean_comfy:
        removed = clean_comfy_dirs(ROOT_DIR)
        print(f"  - Очищено старых файлов ComfyUI (output/temp): {removed}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

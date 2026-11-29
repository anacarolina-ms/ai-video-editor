"""Script CLI para autenticar no Google Drive (OAuth 2.0) e sincronizar os insumos.

Uso:
    python sync_assets.py
"""

from __future__ import annotations

import logging
import sys

from assets_manager import AssetsManager
from config import load_settings, setup_logging
from drive_client import GoogleDriveClient


def main() -> int:
    settings = load_settings(require_secrets=False)
    setup_logging(settings.log_level)
    logger = logging.getLogger("sync_assets")

    drive = GoogleDriveClient(settings)
    manager = AssetsManager(settings, drive_client=drive)

    try:
        logger.info("Iniciando sincronização dos insumos das 14 pastas do Google Drive...")
        downloaded, total = manager.sync_from_drive(interactive=True)
        print(f"\nSincronização concluída! Novos arquivos baixados: {downloaded} | Total indexado: {total}")
        print(manager.summary_stats())
        return 0
    except FileNotFoundError as exc:
        print(f"\n[ERRO] {exc}")
        return 1
    except Exception as exc:
        logger.exception("Erro ao sincronizar insumos: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())

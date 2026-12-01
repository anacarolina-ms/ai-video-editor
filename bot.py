"""Entrypoint raiz retrocompatível para o Telegram Bot (`python bot.py`)."""

from __future__ import annotations

import sys

from apps.bot.main import EditorBotApp, main

__all__ = ["EditorBotApp", "main"]

if __name__ == "__main__":
    sys.exit(main())

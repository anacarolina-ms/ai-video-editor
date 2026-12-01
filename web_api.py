"""Entrypoint raiz retrocompatível para o Web Studio FastAPI (`python web_api.py`)."""

from __future__ import annotations

from apps.web_api.main import create_studio_app, main

__all__ = ["create_studio_app", "main"]

if __name__ == "__main__":
    main()

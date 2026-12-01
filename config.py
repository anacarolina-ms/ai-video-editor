"""Configuração central do Bot Editor de Vídeo no Telegram."""

from __future__ import annotations

import logging
import os
import shutil
import socket
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
PACKAGES_DIR = BASE_DIR / "packages"
if str(PACKAGES_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGES_DIR))
load_dotenv(BASE_DIR / ".env")

# Limites oficiais da Telegram Bot API padrão
TELEGRAM_MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024  # 20 MB via getFile
TELEGRAM_MAX_UPLOAD_BYTES = 49 * 1024 * 1024  # margem segura abaixo de 50 MB


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "sim", "on"}


@dataclass(frozen=True)
class Settings:
    """Configurações tipadas carregadas do ambiente (.env)."""

    telegram_bot_token: str
    allowed_user_id: int
    gemini_api_key: str
    gemini_model: str

    whisper_model: str
    whisper_device: str
    whisper_language: str | None
    use_nvenc: bool

    google_drive_credentials_file: Path
    google_drive_token_file: Path
    google_drive_output_folder_id: str | None
    local_assets_dir: Path | None

    auto_cleanup_temp: bool
    log_level: str
    watermark_text: str = ""
    brand_kit_name: str = "Brand_Kit_Assets"
    brand_terminal_handle: str = "creator@dev"
    render_engine: str = "remotion"
    render_fallback_to_ffmpeg: bool = True
    remotion_concurrency: str = "50%"
    studio_host: str = "127.0.0.1"
    studio_port: int = 8765
    studio_access_token: str = ""

    # Diretórios de trabalho
    base_dir: Path = BASE_DIR
    temp_dir: Path = BASE_DIR / "temp"
    temp_raw_dir: Path = BASE_DIR / "temp" / "raw"
    temp_previews_dir: Path = BASE_DIR / "temp" / "previews"
    temp_final_dir: Path = BASE_DIR / "temp" / "final"
    temp_projects_dir: Path = BASE_DIR / "temp" / "projects"
    temp_proxies_dir: Path = BASE_DIR / "temp" / "proxies"
    temp_exports_dir: Path = BASE_DIR / "temp" / "exports"
    assets_dir: Path = BASE_DIR / "assets"
    assets_sources_file: Path = BASE_DIR / "assets_sources.json"

    def ensure_directories(self) -> None:
        """Garante que todos os diretórios temporários e de insumos existam."""
        for directory in (
            self.temp_dir,
            self.temp_raw_dir,
            self.temp_previews_dir,
            self.temp_final_dir,
            self.temp_projects_dir,
            self.temp_proxies_dir,
            self.temp_exports_dir,
            self.assets_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def studio_public_url(self, project_id: str | None = None) -> str:
        """Retorna a URL acessível do Web Studio (detectando IP da LAN quando STUDIO_HOST=0.0.0.0)."""
        host = self.studio_host
        if host in {"0.0.0.0", "::", ""}:
            host = detect_lan_ip()
        base = f"http://{host}:{self.studio_port}"
        if project_id:
            base = f"{base}/?project={project_id}"
            if self.studio_access_token:
                base = f"{base}&token={self.studio_access_token}"
        elif self.studio_access_token:
            base = f"{base}/?token={self.studio_access_token}"
        return base


def detect_lan_ip() -> str:
    """Descobre o IPv4 local da máquina na rede Wi-Fi/LAN sem depender de internet."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return "127.0.0.1"


def load_settings(*, require_secrets: bool = True) -> Settings:
    """Carrega e valida as configurações a partir do `.env`."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    allowed_raw = os.getenv("ALLOWED_USER_ID", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    if require_secrets:
        missing: list[str] = []
        if not token or token == "seu_token_do_botfather_aqui":
            missing.append("TELEGRAM_BOT_TOKEN")
        if not allowed_raw or allowed_raw == "123456789":
            missing.append("ALLOWED_USER_ID")
        if not gemini_key or gemini_key == "sua_chave_gemini_aqui":
            missing.append("GEMINI_API_KEY")
        if missing:
            raise ValueError(
                f"Variáveis obrigatórias ausentes ou não configuradas no .env: {', '.join(missing)}"
            )

    try:
        allowed_user_id = int(allowed_raw) if allowed_raw else 0
    except ValueError as exc:
        raise ValueError("ALLOWED_USER_ID deve ser um número inteiro válido.") from exc

    cred_raw = os.getenv("GOOGLE_DRIVE_CREDENTIALS_FILE", "credentials.json").strip()
    token_raw = os.getenv("GOOGLE_DRIVE_TOKEN_FILE", "token.json").strip()
    output_folder = os.getenv("GOOGLE_DRIVE_OUTPUT_FOLDER_ID", "").strip() or None
    local_assets_raw = os.getenv("LOCAL_ASSETS_DIR", "").strip()
    whisper_lang = os.getenv("WHISPER_LANGUAGE", "pt").strip() or None

    settings = Settings(
        telegram_bot_token=token,
        allowed_user_id=allowed_user_id,
        gemini_api_key=gemini_key,
        gemini_model=os.getenv("GEMINI_MODEL", "auto").strip(),
        whisper_model=os.getenv("WHISPER_MODEL", "small").strip(),
        whisper_device=os.getenv("WHISPER_DEVICE", "auto").strip().lower(),
        whisper_language=whisper_lang,
        use_nvenc=_parse_bool(os.getenv("USE_NVENC"), default=False),
        render_engine=os.getenv("RENDER_ENGINE", "remotion").strip().lower() or "remotion",
        render_fallback_to_ffmpeg=_parse_bool(os.getenv("RENDER_FALLBACK_TO_FFMPEG"), default=True),
        remotion_concurrency=os.getenv("REMOTION_CONCURRENCY", "50%").strip() or "50%",
        studio_host=os.getenv("STUDIO_HOST", "127.0.0.1").strip() or "127.0.0.1",
        studio_port=int(os.getenv("STUDIO_PORT", "8765").strip() or "8765"),
        studio_access_token=os.getenv("STUDIO_ACCESS_TOKEN", "").strip(),
        google_drive_credentials_file=(
            Path(cred_raw) if Path(cred_raw).is_absolute() else BASE_DIR / cred_raw
        ),
        google_drive_token_file=(
            Path(token_raw) if Path(token_raw).is_absolute() else BASE_DIR / token_raw
        ),
        google_drive_output_folder_id=output_folder,
        local_assets_dir=Path(local_assets_raw) if local_assets_raw else None,
        auto_cleanup_temp=_parse_bool(os.getenv("AUTO_CLEANUP_TEMP"), default=True),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
        watermark_text=os.getenv("WATERMARK_TEXT", "").strip(),
        brand_kit_name=os.getenv("BRAND_KIT_NAME", "Brand_Kit_Assets").strip() or "Brand_Kit_Assets",
        brand_terminal_handle=os.getenv("BRAND_TERMINAL_HANDLE", "creator@dev").strip() or "creator@dev",
    )
    settings.ensure_directories()
    return settings


def setup_logging(level: str = "INFO") -> None:
    """Configura o logging global em formato legível, silenciando spam de rede no modo DEBUG."""
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    for noisy in (
        "httpx",
        "httpx2",
        "httpcore",
        "httpcore2",
        "filelock",
        "huggingface_hub",
        "telegram.ext.ExtBot",
        "telegram.ext.Updater",
        "telegram.ext.Application",
        "asyncio",
    ):
        logging.getLogger(noisy).setLevel(logging.INFO if noisy == "telegram.ext.Application" else logging.WARNING)


def cleanup_paths(*paths: Path | None) -> None:
    """Remove arquivos ou diretórios temporários com segurança."""
    for path in paths:
        if path is None or not path.exists():
            continue
        try:
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning("Não foi possível remover %s", path)

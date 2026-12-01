"""Gerenciador e indexador de insumos de edição (SFX, overlays, imagens e fontes).

Sincroniza as 14 pastas configuradas em `assets_sources.json` via Google Drive API v3
(ou lê diretamente de `LOCAL_ASSETS_DIR` se configurado) e mantém `assets/catalog.json`
para consulta rápida pelo Gemini AI Director e pelo FFmpeg.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Literal

from config import Settings
from drive_client import GoogleDriveClient, extract_drive_folder_id
from models import AssetItem

logger = logging.getLogger(__name__)

AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".gif"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
FONT_EXTS = {".ttf", ".otf"}
SUPPORTED_EXTS = AUDIO_EXTS | VIDEO_EXTS | IMAGE_EXTS | FONT_EXTS

# PNGs legados substituídos por componentes React animados no Remotion (MotionAssets)
_LEGACY_STATIC_PREFIXES = (
    "intro_overlay_",
    "timeskip_",
    "doodle_",
    "sticker_pixel_",
)


def _probe_duration(file_path: Path) -> float | None:
    """Mede a duração de arquivos de áudio/vídeo usando ffprobe, se disponível."""
    if not shutil.which("ffprobe"):
        return None
    try:
        res = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(file_path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return round(float(res.stdout.strip()), 2)
    except Exception:
        return None
    return None


def _classify_asset(file_path: Path, folder_hint: str, duration: float | None) -> Literal["sfx", "bgm", "overlay", "image", "font"] | None:
    ext = file_path.suffix.lower()
    hint = f"{folder_hint} {file_path.stem}".lower()

    if ext in FONT_EXTS:
        return "font"
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "overlay"
    if ext in AUDIO_EXTS:
        if any(k in hint for k in ("bgm", "music", "musica", "trilha", "beat", "lofi")):
            return "bgm"
        if any(k in hint for k in ("sfx", "efeito", "sound", "whoosh", "pop", "click", "riser", "hit")):
            return "sfx"
        if duration is not None and duration > 15.0:
            return "bgm"
        return "sfx"
    return None


def _make_asset_id(category: str, rel_key: str) -> str:
    digest = hashlib.sha1(rel_key.encode("utf-8")).hexdigest()[:8]
    return f"{category}_{digest}"


class AssetsManager:
    """Mantém o catálogo local de insumos sincronizados do Google Drive."""

    def __init__(self, settings: Settings, drive_client: GoogleDriveClient | None = None) -> None:
        self.settings = settings
        self.drive_client = drive_client or GoogleDriveClient(settings)
        self.catalog_path = settings.assets_dir / "catalog.json"
        self._items: list[AssetItem] = []
        self._by_id: dict[str, AssetItem] = {}
        self._by_name: dict[str, AssetItem] = {}
        self.load_catalog()

    def load_catalog(self) -> list[AssetItem]:
        """Carrega `assets/catalog.json` se existir."""
        if not self.catalog_path.exists():
            self._items = []
            self._by_id = {}
            self._by_name = {}
            return []
        try:
            raw = json.loads(self.catalog_path.read_text(encoding="utf-8"))
            loaded = [AssetItem.model_validate(item) for item in raw]
            # Filtra entradas fantasmas cujo arquivo não existe mais em disco
            self._items = [item for item in loaded if Path(item.local_path).is_file()]
            missing_count = len(loaded) - len(self._items)
            if missing_count:
                logger.info(
                    "AssetsManager: %s entrada(s) do catalog.json ignorada(s) por arquivo ausente em disco.",
                    missing_count,
                )
            self._by_id = {item.asset_id: item for item in self._items}
            self._by_name = {item.name.lower(): item for item in self._items}
        except Exception as exc:
            logger.warning("Falha ao ler catalog.json (%s); catálogo iniciado vazio.", exc)
            self._items = []
            self._by_id = {}
            self._by_name = {}
        return self._items

    def _save_catalog(self, items: list[AssetItem]) -> None:
        self.catalog_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [item.model_dump() for item in items]
        self.catalog_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        self._items = items
        self._by_id = {item.asset_id: item for item in items}
        self._by_name = {item.name.lower(): item for item in items}

    def register_local_asset(
        self,
        local_path: Path,
        *,
        category: Literal["sfx", "bgm", "overlay", "image", "font"] | None = None,
        folder_name: str = "Studio_Uploads",
        drive_file_id: str | None = None,
    ) -> AssetItem:
        """Registra imediatamente um insumo local (ex: Drag & Drop no Web Studio) no catalog.json."""
        resolved = local_path.resolve()
        ext = resolved.suffix.lower()
        duration = _probe_duration(resolved) if ext in AUDIO_EXTS | VIDEO_EXTS else None

        if category is None:
            if ext in IMAGE_EXTS:
                category = "image"
            elif ext in VIDEO_EXTS:
                category = "overlay"
            elif ext in AUDIO_EXTS:
                category = "bgm" if (duration is not None and duration >= 20.0) else "sfx"
            elif ext in FONT_EXTS:
                category = "font"
            else:
                category = "overlay"

        rel_key = f"{folder_name}/{resolved.name}"
        asset_id = _make_asset_id(category, rel_key)
        item = AssetItem(
            asset_id=asset_id,
            name=resolved.stem,
            category=category,
            local_path=str(resolved),
            folder_name=folder_name,
            duration=duration,
            drive_file_id=drive_file_id,
        )
        updated = [existing for existing in self._items if existing.asset_id != asset_id]
        updated.append(item)
        self._save_catalog(updated)
        return item

    def update_asset_drive_id(self, asset_id: str, drive_file_id: str) -> None:
        """Atualiza o `drive_file_id` após backup assíncrono no Google Drive."""
        changed = False
        updated: list[AssetItem] = []
        for item in self._items:
            if item.asset_id == asset_id:
                updated.append(item.model_copy(update={"drive_file_id": drive_file_id}))
                changed = True
            else:
                updated.append(item)
        if changed:
            self._save_catalog(updated)

    def load_source_folder_ids(self) -> list[str]:
        """Lê os IDs das 14 pastas em `assets_sources.json`."""
        if not self.settings.assets_sources_file.exists():
            return []
        data = json.loads(self.settings.assets_sources_file.read_text(encoding="utf-8"))
        folder_ids: list[str] = []
        for entry in data.get("folders", []):
            if isinstance(entry, str):
                folder_ids.append(extract_drive_folder_id(entry))
            elif isinstance(entry, dict):
                raw = entry.get("id") or entry.get("url", "")
                if raw:
                    folder_ids.append(extract_drive_folder_id(raw))
        return folder_ids

    def sync_from_drive(self, *, interactive: bool = False) -> tuple[int, int]:
        """Sincroniza todas as pastas configuradas e reconstrói `catalog.json`.

        Retorna `(novos_baixados, total_indexados)`.
        """
        if self.settings.local_assets_dir and self.settings.local_assets_dir.exists():
            logger.info("Indexando insumos da pasta local configurada: %s", self.settings.local_assets_dir)
            items = self._index_directory(self.settings.local_assets_dir)
            self._save_catalog(items)
            return 0, len(items)

        folder_ids = self.load_source_folder_ids()
        if not folder_ids:
            logger.warning("Nenhuma pasta configurada em %s.", self.settings.assets_sources_file)
            return 0, 0

        self.drive_client.authenticate(interactive=interactive)
        drive_root = self.settings.assets_dir / "drive"
        drive_root.mkdir(parents=True, exist_ok=True)

        downloaded_count = 0
        for idx, folder_id in enumerate(folder_ids, start=1):
            logger.info("[%d/%d] Listando pasta do Drive: %s", idx, len(folder_ids), folder_id)
            try:
                files = self.drive_client.list_folder_files_recursive(folder_id)
            except Exception as exc:
                logger.error("Erro ao listar pasta %s: %s", folder_id, exc)
                continue

            for meta in files:
                ext = Path(meta.name).suffix.lower()
                if ext not in SUPPORTED_EXTS:
                    continue
                dest = drive_root / Path(meta.folder_path) / meta.name
                if dest.exists() and (meta.size is None or dest.stat().st_size == meta.size):
                    continue
                try:
                    logger.info("Baixando insumo: %s/%s", meta.folder_path, meta.name)
                    self.drive_client.download_file_by_id(meta.file_id, dest)
                    downloaded_count += 1
                except Exception as exc:
                    logger.warning("Falha ao baixar %s: %s", meta.name, exc)

        items = self._index_directory(drive_root)
        self._save_catalog(items)
        return downloaded_count, len(items)

    async def sync_from_drive_async(self, *, interactive: bool = False) -> tuple[int, int]:
        return await asyncio.to_thread(self.sync_from_drive, interactive=interactive)

    def _index_directory(self, root_dir: Path) -> list[AssetItem]:
        """Percorre o diretório local de insumos e monta o catálogo."""
        items: list[AssetItem] = []
        if not root_dir.exists():
            return items

        for path in sorted(root_dir.rglob("*")):
            if not path.is_file():
                continue
            ext = path.suffix.lower()
            if ext not in SUPPORTED_EXTS:
                continue
            rel = path.relative_to(root_dir)
            folder_name = rel.parent.as_posix() if rel.parent != Path(".") else ""
            duration = _probe_duration(path) if ext in (AUDIO_EXTS | VIDEO_EXTS) else None
            category = _classify_asset(path, folder_name, duration)
            if not category:
                continue
            asset_id = _make_asset_id(category, rel.as_posix())
            items.append(
                AssetItem(
                    asset_id=asset_id,
                    name=path.stem,
                    category=category,
                    local_path=str(path.resolve()),
                    folder_name=folder_name,
                    duration=duration,
                )
            )
        return items

    @property
    def items(self) -> list[AssetItem]:
        return list(self._items)

    def valid_asset_ids(self) -> set[str]:
        return set(self._by_id.keys()) | set(self._by_name.keys())

    def resolve_asset_id(self, id_or_name: str) -> str | None:
        """Resolve tanto o hash `asset_id` quanto o `name` do arquivo para o `asset_id` canônico."""
        if id_or_name in self._by_id:
            return id_or_name
        stem = Path(id_or_name).stem.lower()
        item = self._by_name.get(id_or_name.lower()) or self._by_name.get(stem)
        return item.asset_id if item else None

    def get_asset(self, asset_id: str) -> AssetItem | None:
        """Retorna o `AssetItem` correspondente a um ID ou nome do catálogo."""
        canonical = self.resolve_asset_id(asset_id)
        if not canonical:
            return None
        return self._by_id.get(canonical)

    def resolve_asset_path(self, asset_id: str) -> Path | None:
        item = self.get_asset(asset_id)
        if not item:
            return None
        path = Path(item.local_path)
        return path if path.exists() else None

    def get_fonts_dir(self) -> Path | None:
        """Retorna um diretório contendo fontes customizadas, se houver."""
        for item in self._items:
            if item.category == "font":
                path = Path(item.local_path)
                if path.exists():
                    return path.parent
        return None

    def summary_stats(self) -> str:
        """Resumo amigável para exibir no comando `/insumos` do Telegram."""
        if not self._items:
            return (
                "Nenhum insumo indexado ainda.\n"
                "Rode `python sync_assets.py` no terminal (ou `/sync_assets` após autenticar no Drive)."
            )
        counts = Counter(item.category for item in self._items)
        lines = [f"Insumos indexados ({len(self._items)} no total):"]
        for cat in ("sfx", "bgm", "overlay", "image", "font"):
            if counts.get(cat):
                lines.append(f"- {cat.upper()}: {counts[cat]}")
        return "\n".join(lines)

    def get_prompt_catalog(self, query: str = "", max_per_category: int = 35) -> str:
        """Gera lista textual enxuta dos insumos, priorizando itens relevantes ao pedido."""
        if not self._items:
            return "Nenhum insumo de áudio/visual local disponível no catálogo."

        import re

        raw_tokens = re.findall(r"[a-zA-Z0-9À-ÿ]{3,}", query.lower())
        tokens: set[str] = set()
        for tok in raw_tokens:
            tokens.add(tok)
            if len(tok) >= 5 and tok.endswith("s"):
                tokens.add(tok[:-1])

        brand_dir_hint = self.settings.brand_kit_name.lower()

        def _score(item: AssetItem) -> tuple[int, int, int]:
            folder_low = item.folder_name.lower()
            name_low = item.name.lower()
            is_meme = 1 if ("meme" in folder_low or "meme" in name_low or "gif" in folder_low or "reaction" in folder_low) else 0
            is_brand_kit = 1 if (brand_dir_hint in folder_low or "brand_kit" in folder_low or "kit_identidade" in folder_low) else 0
            if not tokens:
                return (is_meme, is_brand_kit, 0)
            haystack = f"{name_low} {folder_low}"
            kw_hits = sum(1 for tok in tokens if tok in haystack)
            return (is_meme, is_brand_kit, kw_hits)

        grouped: dict[str, list[AssetItem]] = {"sfx": [], "bgm": [], "overlay": [], "image": []}
        for item in self._items:
            if item.category == "image" and item.name.lower().startswith(_LEGACY_STATIC_PREFIXES):
                continue
            if item.category in grouped:
                grouped[item.category].append(item)

        lines: list[str] = []
        for cat, cat_items in grouped.items():
            if not cat_items:
                continue
            ranked = sorted(
                cat_items,
                key=lambda it: (-_score(it)[0], -_score(it)[1], -_score(it)[2], it.folder_name, it.name),
            )
            lines.append(f"### {cat.upper()} ({len(cat_items)} disponíveis)")
            for item in ranked[:max_per_category]:
                dur = f" ({item.duration:.1f}s)" if item.duration else ""
                folder = f" [{item.folder_name}]" if item.folder_name else ""
                lines.append(f"- id={item.asset_id} | nome={item.name}{dur}{folder}")
            if len(cat_items) > max_per_category:
                lines.append(f"... e mais {len(cat_items) - max_per_category} arquivos nesta categoria.")
        return "\n".join(lines)

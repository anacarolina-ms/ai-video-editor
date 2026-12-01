"""Cliente Google Drive API v3 (OAuth 2.0 Desktop) + fallback gdown.

Responsabilidades:
- Listar e baixar arquivos de pastas compartilhadas ("Compartilhado comigo") para insumos.
- Baixar vídeos brutos (> 20 MB) enviados por link do Google Drive.
- Fazer upload resumível do vídeo final em 4K para uma pasta no Google Drive e devolver o link.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from config import Settings

logger = logging.getLogger(__name__)

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive"]
DEFAULT_OUTPUT_FOLDER_NAME = "Telegram Video Editor - 4K"

_DRIVE_FILE_PATTERNS = (
    re.compile(r"/file/d/([a-zA-Z0-9_-]+)"),
    re.compile(r"[?&]id=([a-zA-Z0-9_-]+)"),
    re.compile(r"/d/([a-zA-Z0-9_-]+)"),
)
_DRIVE_FOLDER_PATTERN = re.compile(r"/folders/([a-zA-Z0-9_-]+)")


@dataclass(frozen=True)
class DriveFileMeta:
    """Metadados essenciais de um arquivo no Google Drive."""

    file_id: str
    name: str
    mime_type: str
    size: int | None
    folder_path: str


def extract_drive_file_id(url: str) -> str | None:
    """Extrai o file_id de links comuns do Google Drive."""
    for pattern in _DRIVE_FILE_PATTERNS:
        match = pattern.search(url)
        if match:
            return match.group(1)
    return None


def extract_drive_folder_id(url_or_id: str) -> str:
    """Extrai o folder_id de uma URL de pasta do Drive ou devolve o próprio ID."""
    match = _DRIVE_FOLDER_PATTERN.search(url_or_id)
    return match.group(1) if match else url_or_id.strip()


def is_google_drive_url(text: str) -> bool:
    """Verifica se o texto contém um link do Google Drive."""
    return "drive.google.com" in text.lower() or "docs.google.com" in text.lower()


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", name).strip()
    return cleaned or "unnamed_file"


class GoogleDriveClient:
    """Wrapper prático sobre a Google Drive API v3 com suporte assíncrono."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._service: Any | None = None

    @property
    def is_configured(self) -> bool:
        return self.settings.google_drive_credentials_file.exists() or self.settings.google_drive_token_file.exists()

    def _load_credentials(self, *, interactive: bool = True) -> Any:
        """Carrega ou renova credenciais OAuth 2.0 do Google Drive."""
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow

        creds: Credentials | None = None
        token_path = self.settings.google_drive_token_file
        cred_path = self.settings.google_drive_credentials_file

        if token_path.exists():
            creds = Credentials.from_authorized_user_file(str(token_path), DRIVE_SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                logger.info("Renovando token OAuth do Google Drive...")
                creds.refresh(Request())
            else:
                if not cred_path.exists():
                    raise FileNotFoundError(
                        f"Arquivo '{cred_path.name}' não encontrado. "
                        "Siga o passo a passo do README.md para baixar as credenciais OAuth do Google Cloud."
                    )
                if not interactive:
                    raise RuntimeError(
                        "Token OAuth do Google Drive não encontrado. "
                        "Execute `python sync_assets.py` no terminal para autenticar no navegador."
                    )
                logger.info("Abrindo navegador para autenticar sua conta Google Drive...")
                flow = InstalledAppFlow.from_client_secrets_file(str(cred_path), DRIVE_SCOPES)
                creds = flow.run_local_server(port=0)

            token_path.write_text(creds.to_json(), encoding="utf-8")
            logger.info("Token OAuth salvo em %s", token_path)

        return creds

    def authenticate(self, *, interactive: bool = True) -> Any:
        """Autentica via OAuth 2.0 Desktop e retorna o recurso `drive` v3."""
        if self._service is not None:
            return self._service

        import httplib2
        from google_auth_httplib2 import AuthorizedHttp
        from googleapiclient.discovery import build

        creds = self._load_credentials(interactive=interactive)
        authed_http = AuthorizedHttp(creds, http=httplib2.Http(timeout=20))
        self._service = build("drive", "v3", http=authed_http, cache_discovery=False)
        return self._service

    def get_folder_name(self, folder_id: str) -> str:
        """Retorna o nome legível de uma pasta do Google Drive."""
        service = self.authenticate(interactive=False)
        meta = (
            service.files()
            .get(fileId=folder_id, fields="id,name", supportsAllDrives=True)
            .execute()
        )
        return _sanitize_filename(meta.get("name", folder_id))

    def list_folder_files_recursive(
        self,
        folder_id: str,
        *,
        prefix: str = "",
        max_depth: int = 4,
    ) -> list[DriveFileMeta]:
        """Lista recursivamente arquivos de uma pasta (incluindo pastas compartilhadas)."""
        service = self.authenticate(interactive=False)
        results: list[DriveFileMeta] = []

        if max_depth < 0:
            return results

        if not prefix:
            try:
                prefix = self.get_folder_name(folder_id)
            except Exception as exc:
                logger.warning("Não foi possível obter nome da pasta %s: %s", folder_id, exc)
                prefix = folder_id

        page_token: str | None = None
        query = f"'{folder_id}' in parents and trashed = false"

        while True:
            response = (
                service.files()
                .list(
                    q=query,
                    spaces="drive",
                    fields="nextPageToken, files(id, name, mimeType, size)",
                    pageSize=200,
                    pageToken=page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            for item in response.get("files", []):
                mime = item.get("mimeType", "")
                safe_name = _sanitize_filename(item.get("name", item["id"]))
                if mime == "application/vnd.google-apps.folder":
                    sub_prefix = f"{prefix}/{safe_name}"
                    results.extend(
                        self.list_folder_files_recursive(
                            item["id"],
                            prefix=sub_prefix,
                            max_depth=max_depth - 1,
                        )
                    )
                elif not mime.startswith("application/vnd.google-apps."):
                    size_val = int(item["size"]) if item.get("size") is not None else None
                    results.append(
                        DriveFileMeta(
                            file_id=item["id"],
                            name=safe_name,
                            mime_type=mime,
                            size=size_val,
                            folder_path=prefix,
                        )
                    )

            page_token = response.get("nextPageToken")
            if not page_token:
                break

        return results

    def download_file_by_id(self, file_id: str, dest_path: Path) -> Path:
        """Baixa um arquivo específico via Google Drive API v3."""
        from googleapiclient.http import MediaIoBaseDownload

        service = self.authenticate(interactive=False)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        request = service.files().get_media(fileId=file_id, supportsAllDrives=True)

        with io.FileIO(str(dest_path), mode="wb") as fh:
            downloader = MediaIoBaseDownload(fh, request, chunksize=10 * 1024 * 1024)
            done = False
            while not done:
                _, done = downloader.next_chunk()

        return dest_path

    def download_video_from_url(self, url: str, output_dir: Path) -> Path:
        """Baixa um vídeo bruto de link do Drive usando OAuth API (preferencial) ou gdown."""
        output_dir.mkdir(parents=True, exist_ok=True)
        file_id = extract_drive_file_id(url)

        if file_id and self.settings.google_drive_token_file.exists():
            try:
                service = self.authenticate(interactive=False)
                meta = (
                    service.files()
                    .get(fileId=file_id, fields="id,name", supportsAllDrives=True)
                    .execute()
                )
                filename = _sanitize_filename(meta.get("name", f"{file_id}.mp4"))
                if "." not in filename:
                    filename += ".mp4"
                dest = output_dir / filename
                logger.info("Baixando vídeo via Google Drive API: %s", filename)
                return self.download_file_by_id(file_id, dest)
            except Exception as exc:
                logger.warning("Falha via Drive API (%s); tentando fallback com gdown...", exc)

        # Fallback via gdown (funciona para links públicos sem OAuth)
        import gdown

        logger.info("Baixando vídeo via gdown: %s", url)
        downloaded = gdown.download(url=url, output=str(output_dir) + "/", quiet=False, fuzzy=True)
        if not downloaded:
            raise RuntimeError(
                "Não foi possível baixar o arquivo do Google Drive. "
                "Verifique se o link está compartilhado ou se o OAuth (`python sync_assets.py`) está autenticado."
            )
        return Path(downloaded)

    async def download_video_from_url_async(self, url: str, output_dir: Path) -> Path:
        """Versão assíncrona de download para não bloquear o loop do Telegram."""
        return await asyncio.to_thread(self.download_video_from_url, url, output_dir)

    def _get_or_create_output_folder(self) -> str:
        """Retorna GOOGLE_DRIVE_OUTPUT_FOLDER_ID ou cria/reutiliza pasta padrão no Meu Drive."""
        if self.settings.google_drive_output_folder_id:
            return extract_drive_folder_id(self.settings.google_drive_output_folder_id)

        service = self.authenticate(interactive=False)
        safe_folder_name = DEFAULT_OUTPUT_FOLDER_NAME.replace("'", "\\'")
        query = (
            f"name = '{safe_folder_name}' and "
            "mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        )
        found = (
            service.files()
            .list(q=query, spaces="drive", fields="files(id,name)", pageSize=1)
            .execute()
            .get("files", [])
        )
        if found:
            return found[0]["id"]

        created = (
            service.files()
            .create(
                body={
                    "name": DEFAULT_OUTPUT_FOLDER_NAME,
                    "mimeType": "application/vnd.google-apps.folder",
                },
                fields="id",
            )
            .execute()
        )
        logger.info("Pasta '%s' criada no Google Drive (id=%s)", DEFAULT_OUTPUT_FOLDER_NAME, created["id"])
        return created["id"]

    def upload_video_4k(
        self,
        local_path: Path,
        *,
        remote_name: str | None = None,
        progress_callback: Callable[[int], None] | None = None,
    ) -> tuple[str, str]:
        """Faz upload resumível do vídeo 4K para o Google Drive e retorna (file_id, web_view_link)."""
        from googleapiclient.http import MediaFileUpload

        service = self.authenticate(interactive=False)
        folder_id = self._get_or_create_output_folder()
        file_metadata = {
            "name": remote_name or local_path.name,
            "parents": [folder_id],
        }
        media = MediaFileUpload(
            str(local_path),
            mimetype="video/mp4",
            chunksize=10 * 1024 * 1024,  # 10 MB por bloco
            resumable=True,
        )
        request = service.files().create(
            body=file_metadata,
            media_body=media,
            fields="id, webViewLink",
            supportsAllDrives=True,
        )

        response: dict[str, Any] | None = None
        last_pct = -1
        while response is None:
            status, response = request.next_chunk()
            if status and progress_callback:
                pct = int(status.progress() * 100)
                if pct != last_pct:
                    last_pct = pct
                    progress_callback(pct)

        file_id = response["id"]
        web_link = response.get("webViewLink") or f"https://drive.google.com/file/d/{file_id}/view"
        logger.info("Upload 4K concluído no Google Drive: %s", web_link)
        return file_id, web_link

    async def upload_video_4k_async(
        self,
        local_path: Path,
        *,
        remote_name: str | None = None,
        progress_callback: Callable[[int], None] | None = None,
    ) -> tuple[str, str]:
        """Versão assíncrona do upload resumível 4K."""
        return await asyncio.to_thread(
            self.upload_video_4k,
            local_path,
            remote_name=remote_name,
            progress_callback=progress_callback,
        )

    def _get_or_create_named_folder(self, folder_name: str) -> str:
        """Cria ou reutiliza uma pasta nomeada na raiz do Meu Drive."""
        service = self.authenticate(interactive=False)
        safe_name = folder_name.replace("'", "\\'")
        query = (
            f"name = '{safe_name}' and "
            "mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        )
        found = (
            service.files()
            .list(q=query, spaces="drive", fields="files(id,name)", pageSize=1)
            .execute()
            .get("files", [])
        )
        if found:
            return found[0]["id"]
        created = (
            service.files()
            .create(
                body={
                    "name": folder_name,
                    "mimeType": "application/vnd.google-apps.folder",
                },
                fields="id",
            )
            .execute()
        )
        return created["id"]

    def upload_studio_asset(
        self,
        local_path: Path,
        *,
        folder_name: str = "Studio_Uploads",
        remote_name: str | None = None,
    ) -> tuple[str, str]:
        """Faz backup de um insumo enviado pelo Web Studio para a pasta `Studio_Uploads` no Drive.

        Usa `AuthorizedSession` (requests/urllib3) em vez de `httplib2` para evitar
        timeouts de IPv6 (`WinError 10060`) no Windows.
        """
        import json
        import mimetypes
        from google.auth.transport.requests import AuthorizedSession

        creds = self._load_credentials(interactive=False)
        session = AuthorizedSession(creds)
        safe_folder = folder_name.replace("'", "\\'")
        query = (
            f"name = '{safe_folder}' and "
            "mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        )
        list_resp = session.get(
            "https://www.googleapis.com/drive/v3/files",
            params={"q": query, "spaces": "drive", "fields": "files(id,name)", "pageSize": 1},
            timeout=25,
        )
        list_resp.raise_for_status()
        found = list_resp.json().get("files", [])
        if found:
            folder_id = found[0]["id"]
        else:
            create_folder_resp = session.post(
                "https://www.googleapis.com/drive/v3/files",
                params={"fields": "id"},
                json={"name": folder_name, "mimeType": "application/vnd.google-apps.folder"},
                timeout=25,
            )
            create_folder_resp.raise_for_status()
            folder_id = create_folder_resp.json()["id"]

        mime, _ = mimetypes.guess_type(str(local_path))
        metadata = {"name": remote_name or local_path.name, "parents": [folder_id]}
        with local_path.open("rb") as fh:
            upload_resp = session.post(
                "https://www.googleapis.com/upload/drive/v3/files",
                params={"uploadType": "multipart", "fields": "id,webViewLink", "supportsAllDrives": "true"},
                files={
                    "metadata": ("metadata", json.dumps(metadata), "application/json; charset=UTF-8"),
                    "file": (local_path.name, fh, mime or "application/octet-stream"),
                },
                timeout=60,
            )
        upload_resp.raise_for_status()
        created = upload_resp.json()
        file_id = created["id"]
        web_link = created.get("webViewLink") or f"https://drive.google.com/file/d/{file_id}/view"
        logger.info("Asset '%s' salvo no Google Drive (%s): %s", local_path.name, folder_name, web_link)
        return file_id, web_link

"""Servidor HTTP local efêmero com suporte a Range requests para o Remotion."""

from __future__ import annotations

import logging
import mimetypes
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")

# Garante MIME types corretos no Windows (especialmente fontes e mídia)
mimetypes.add_type("font/ttf", ".ttf")
mimetypes.add_type("font/otf", ".otf")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("audio/wav", ".wav")
mimetypes.add_type("audio/mpeg", ".mp3")
mimetypes.add_type("audio/mp4", ".m4a")
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("video/quicktime", ".mov")


class _HighBacklogThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer com fila TCP alta para rajadas simultâneas do Remotion (fontes + áudio + vídeo)."""

    request_queue_size = 128
    allow_reuse_address = True
    daemon_threads = True


class EphemeralMediaServer:
    """Servidor HTTP local (127.0.0.1:0) que serve apenas arquivos explicitamente registrados.

    Suporta ``Range`` requests (HTTP 206 Partial Content) exigidos pelo ``<OffthreadVideo>``
    e ``<Audio>`` do Remotion, além de CORS para carregamento de fontes via ``FontFace``.
    """

    def __init__(self) -> None:
        self._files: dict[str, Path] = {}
        self._path_to_key: dict[Path, str] = {}
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int = 0

    @property
    def base_url(self) -> str:
        if self._port <= 0:
            raise RuntimeError("EphemeralMediaServer não foi iniciado.")
        return f"http://127.0.0.1:{self._port}"

    def start(self) -> None:
        if self._server is not None:
            return
        files_map = self._files

        class _MediaHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 30

            def handle(self) -> None:
                try:
                    super().handle()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                    pass

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                logger.debug("MediaServer: " + format, *args)

            def _send_cors(self) -> None:
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Range, Content-Type")
                self.send_header("Accept-Ranges", "bytes")

            def do_OPTIONS(self) -> None:  # noqa: N802
                self.send_response(204)
                self._send_cors()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_HEAD(self) -> None:  # noqa: N802
                self._serve(send_body=False)

            def do_GET(self) -> None:  # noqa: N802
                self._serve(send_body=True)

            def _serve(self, *, send_body: bool) -> None:
                key = self.path.split("?", 1)[0].lstrip("/")
                file_path = files_map.get(key)
                if file_path is None or not file_path.is_file():
                    body = b"Not Found"
                    self.send_response(404)
                    self._send_cors()
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    if send_body:
                        self.wfile.write(body)
                    return

                file_size = file_path.stat().st_size
                mime_type, _ = mimetypes.guess_type(str(file_path))
                content_type = mime_type or "application/octet-stream"

                range_header = self.headers.get("Range")
                start = 0
                end = file_size - 1
                status = 200

                if range_header:
                    match = _RANGE_RE.match(range_header.strip())
                    if match:
                        raw_start, raw_end = match.groups()
                        if raw_start:
                            start = int(raw_start)
                        if raw_end:
                            end = int(raw_end)
                        elif not raw_start and raw_end:
                            # Suffix range: bytes=-N
                            suffix = int(raw_end)
                            start = max(0, file_size - suffix)
                            end = file_size - 1

                        if start >= file_size or start > end:
                            self.send_response(416)
                            self._send_cors()
                            self.send_header("Content-Range", f"bytes */{file_size}")
                            self.send_header("Content-Length", "0")
                            self.end_headers()
                            return

                        end = min(end, file_size - 1)
                        status = 206

                content_length = max(0, end - start + 1)
                self.send_response(status)
                self._send_cors()
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(content_length))
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.end_headers()

                if not send_body or content_length == 0:
                    return

                try:
                    with file_path.open("rb") as fh:
                        fh.seek(start)
                        remaining = content_length
                        chunk_size = 256 * 1024
                        while remaining > 0:
                            chunk = fh.read(min(chunk_size, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        self._server = _HighBacklogThreadingHTTPServer(("127.0.0.1", 0), _MediaHandler)
        self._port = int(self._server.server_address[1])
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name=f"remotion-media-{self._port}",
            daemon=True,
        )
        self._thread.start()
        logger.debug("EphemeralMediaServer iniciado em %s", self.base_url)

    def register(self, path: Path) -> str:
        """Registra um arquivo local na whitelist e retorna sua URL HTTP local."""
        resolved = path.resolve()
        if resolved in self._path_to_key:
            return f"{self.base_url}/{self._path_to_key[resolved]}"

        suffix = resolved.suffix.lower() or ".bin"
        key = f"m{len(self._files)}{suffix}"
        self._files[key] = resolved
        self._path_to_key[resolved] = key
        return f"{self.base_url}/{key}"

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            finally:
                self._server = None
                self._thread = None
                self._port = 0

    def __enter__(self) -> EphemeralMediaServer:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()

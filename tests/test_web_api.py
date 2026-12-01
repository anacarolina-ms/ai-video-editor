"""Testes unitários para o backend FastAPI do Web Studio (web_api.py)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from assets_manager import AssetsManager
from config import Settings
from core.state_store import StateStore
from models import (
    CutSegment,
    EditPlan,
    Transcript,
    TranscriptSegment,
    VideoMetadata,
    WordTimestamp,
)
from web_api import create_studio_app


def _make_settings(tmp_path: Path, *, token: str = "") -> Settings:
    return Settings(
        telegram_bot_token="test",
        allowed_user_id=1,
        gemini_api_key="",
        gemini_model="auto",
        whisper_model="small",
        whisper_device="cpu",
        whisper_language="pt",
        use_nvenc=False,
        google_drive_credentials_file=tmp_path / "cred.json",
        google_drive_token_file=tmp_path / "tok.json",
        google_drive_output_folder_id=None,
        local_assets_dir=None,
        auto_cleanup_temp=False,
        log_level="WARNING",
        studio_host="127.0.0.1",
        studio_port=8765,
        studio_access_token=token,
        base_dir=tmp_path,
        temp_dir=tmp_path / "temp",
        temp_raw_dir=tmp_path / "temp" / "raw",
        temp_previews_dir=tmp_path / "temp" / "previews",
        temp_final_dir=tmp_path / "temp" / "final",
        temp_projects_dir=tmp_path / "temp" / "projects",
        temp_proxies_dir=tmp_path / "temp" / "proxies",
        temp_exports_dir=tmp_path / "temp" / "exports",
        assets_dir=tmp_path / "assets",
        assets_sources_file=tmp_path / "assets_sources.json",
    )


def _seed_project(store: StateStore, tmp_path: Path) -> str:
    raw = tmp_path / "temp" / "raw" / "clip.mp4"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(b"0123456789ABCDEF" * 4)

    store.create_project(
        project_id="p_web_1",
        user_id=1,
        raw_video_path=str(raw),
        metadata=VideoMetadata(width=1080, height=1920, duration=8.0, fps=30.0, has_audio=True),
        transcript=Transcript(
            language="pt",
            duration=8.0,
            full_text="Oi humm teste",
            segments=[
                TranscriptSegment(
                    start=0.5,
                    end=3.0,
                    text="Oi humm teste",
                    words=[
                        WordTimestamp(word="Oi", start=0.5, end=1.0),
                        WordTimestamp(word="humm", start=1.1, end=1.5),
                        WordTimestamp(word="teste", start=1.6, end=2.2),
                    ],
                )
            ],
        ),
    )
    return "p_web_1"


def test_web_api_token_auth_and_health(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, token="segredo-lan")
    store = StateStore(cfg.temp_dir / "state.db")
    app = create_studio_app(cfg, state_store=store, assets_manager=AssetsManager(cfg))
    client = TestClient(app)

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/projects", headers={"X-Studio-Token": "errado"}).status_code == 401
    assert client.get("/api/projects", headers={"X-Studio-Token": "segredo-lan"}).status_code == 200
    assert client.get("/api/projects?token=segredo-lan").status_code == 200


def test_web_api_project_plan_versioning_undo_and_range_media(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    store = StateStore(cfg.temp_dir / "state.db")
    pid = _seed_project(store, tmp_path)
    app = create_studio_app(cfg, state_store=store, assets_manager=AssetsManager(cfg))
    client = TestClient(app)

    detail = client.get(f"/api/projects/{pid}").json()
    assert detail["project_id"] == pid
    assert detail["hesitation_indices"] == [1]  # "humm"
    media_url = detail["remotion_props"]["sourceVideoUrl"]
    assert media_url.startswith("/api/media/")

    # Streaming Range 206 Partial Content
    r_range = client.get(media_url, headers={"Range": "bytes=0-9"})
    assert r_range.status_code == 206
    assert r_range.content == b"0123456789"
    assert r_range.headers["content-range"] == "bytes 0-9/64"

    # Salva v1 e v2 via PUT /plan e testa /undo
    p1 = EditPlan(summary_pt="v1", segments=[CutSegment(start=0.5, end=3.0)])
    p2 = EditPlan(summary_pt="v2", segments=[CutSegment(start=0.5, end=2.0)])
    res1 = client.put(f"/api/projects/{pid}/plan", json={"plan": p1.model_dump(), "instruction": "v1"})
    res2 = client.put(f"/api/projects/{pid}/plan", json={"plan": p2.model_dump(), "instruction": "v2"})
    assert res1.status_code == 200 and res1.json()["version"] == 1
    assert res2.status_code == 200 and res2.json()["version"] == 2

    res_undo = client.post(f"/api/projects/{pid}/undo")
    assert res_undo.status_code == 200
    assert res_undo.json()["version"] == 1
    assert res_undo.json()["plan"]["summary_pt"] == "v1"


def test_web_api_export_capcut_cloud_endpoint(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    store = StateStore(cfg.temp_dir / "state.db")
    pid = _seed_project(store, tmp_path)
    app = create_studio_app(cfg, state_store=store, assets_manager=AssetsManager(cfg))
    client = TestClient(app)

    res = client.post(f"/api/projects/{pid}/export", json={"target": "capcut_cloud"})
    assert res.status_code == 200
    data = res.json()
    assert data["target"] == "capcut_cloud"
    assert Path(data["primary_path"]).is_file()


def test_web_api_upload_custom_asset_registers_in_catalog(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path)
    store = StateStore(cfg.temp_dir / "state.db")
    am = AssetsManager(cfg)
    app = create_studio_app(cfg, state_store=store, assets_manager=am)
    client = TestClient(app)

    # Formato bloqueado
    bad = client.post(
        "/api/assets/upload",
        files={"file": ("script.exe", b"nope", "application/octet-stream")},
    )
    assert bad.status_code == 400

    # Upload válido de imagem PNG
    resp = client.post(
        "/api/assets/upload",
        files={"file": ("meu meme.png", b"\x89PNG\r\n\x1a\nfakedata", "image/png")},
        data={"backup_to_drive": "false"},
    )
    assert resp.status_code == 200
    body = resp.json()
    asset = body["asset"]
    assert asset["category"] == "image"
    assert asset["asset_id"].startswith("image_")
    assert Path(asset["local_path"]).is_file()
    assert am.get_asset(asset["asset_id"]) is not None

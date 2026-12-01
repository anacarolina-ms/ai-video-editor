"""Testes unitários para os exportadores plugáveis (CleanBundle, CapCutLocalDraft e CapCutCloud)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from exporters import (
    CapCutCloudExporter,
    CapCutLocalDraftExporter,
    ExportRequest,
    create_exporter,
    list_exporters,
)
from exporters.base import build_srt_content, format_srt_timestamp
from exporters.clean_bundle import _build_clean_cut_ffmpeg_command
from models import (
    AssetItem,
    AudioAssetCue,
    AudioPolishConfig,
    CutSegment,
    EditPlan,
    FramingConfig,
    SubtitleConfig,
    SubtitleReplacement,
    Transcript,
    TranscriptSegment,
    VideoMetadata,
    WordTimestamp,
)


class _DummyAssetsManager:
    def __init__(self, assets: dict[str, AssetItem]) -> None:
        self._assets = assets

    def get_asset(self, asset_id: str) -> AssetItem | None:
        return self._assets.get(asset_id)


def _sample_request(tmp_path: Path) -> tuple[ExportRequest, _DummyAssetsManager]:
    raw_video = tmp_path / "raw.mp4"
    raw_video.write_bytes(b"fake-mp4")
    sfx_file = tmp_path / "whoosh.wav"
    sfx_file.write_bytes(b"fake-wav")

    transcript = Transcript(
        language="pt",
        duration=10.0,
        full_text="Ola mundo do piton",
        segments=[
            TranscriptSegment(
                start=1.0,
                end=4.0,
                text="Ola mundo do piton",
                words=[
                    WordTimestamp(word="Ola", start=1.0, end=1.4),
                    WordTimestamp(word="mundo", start=1.5, end=2.0),
                    WordTimestamp(word="do", start=2.1, end=2.3),
                    WordTimestamp(word="piton", start=2.4, end=3.0),
                ],
            )
        ],
    )
    plan = EditPlan(
        summary_pt="Teste exportação",
        segments=[
            CutSegment(start=1.0, end=3.2, reason="Trecho 1"),
            CutSegment(start=5.0, end=7.0, reason="Trecho 2"),
        ],
        subtitles=SubtitleConfig(enabled=True, style="reels_yellow", max_words_per_line=4),
        subtitle_replacements=[SubtitleReplacement(wrong="piton", correct="Python")],
        framing=FramingConfig(aspect_ratio="9:16"),
        audio_polish=AudioPolishConfig(warm_voice_eq=True, smooth_compressor=True),
        audio_cues=[AudioAssetCue(asset_id="sfx_1", kind="sfx", start=0.8, end=1.5, volume_db=-6.0)],
    )
    req = ExportRequest(
        project_id="proj123",
        raw_video_path=raw_video,
        metadata=VideoMetadata(width=1920, height=1080, duration=10.0, fps=30.0, has_audio=True),
        transcript=transcript,
        plan=plan,
        output_dir=tmp_path / "exports",
        project_name="TesteProjeto",
    )
    assets = _DummyAssetsManager(
        {
            "sfx_1": AssetItem(
                asset_id="sfx_1",
                name="Whoosh Curto",
                category="sfx",
                local_path=str(sfx_file),
                duration=0.7,
            )
        }
    )
    return req, assets


def test_format_srt_timestamp_and_build_srt_content(tmp_path: Path) -> None:
    assert format_srt_timestamp(0.0) == "00:00:00,000"
    assert format_srt_timestamp(65.432) == "00:01:05,432"

    req, _ = _sample_request(tmp_path)
    srt = build_srt_content(req.transcript, req.plan)
    assert "00:00:00,000 --> 00:00:02,000" in srt
    assert "Ola mundo do Python" in srt


def test_clean_bundle_ffmpeg_command_has_cuts_and_voice_polish_without_subtitles(tmp_path: Path) -> None:
    req, _ = _sample_request(tmp_path)
    cmd = _build_clean_cut_ffmpeg_command(req, tmp_path / "clean_cut.mp4")
    joined = " ".join(cmd)
    assert "trim=start=1.000:end=3.200" in joined
    assert "trim=start=5.000:end=7.000" in joined
    assert "equalizer=" in joined
    assert "acompressor=" in joined
    assert "scale=1080:1920" in joined
    assert ".ass" not in joined
    assert "subtitles=" not in joined


@pytest.mark.asyncio
async def test_capcut_local_draft_exporter_generates_valid_microsecond_timeline(tmp_path: Path) -> None:
    req, assets = _sample_request(tmp_path)
    fake_capcut_dir = tmp_path / "capcut_drafts"
    fake_capcut_dir.mkdir()

    exporter = CapCutLocalDraftExporter(
        SimpleNamespace(),  # type: ignore[arg-type]
        assets,  # type: ignore[arg-type]
        capcut_drafts_dir=fake_capcut_dir,
    )
    res = await exporter.export(req)

    assert res.target == "capcut_local"
    assert (fake_capcut_dir / "TesteProjeto" / "draft_content.json").is_file()
    assert (fake_capcut_dir / "TesteProjeto" / "draft_meta_info.json").is_file()

    content = json.loads((fake_capcut_dir / "TesteProjeto" / "draft_content.json").read_text(encoding="utf-8"))
    assert content["canvas_config"]["width"] == 1080
    assert content["canvas_config"]["height"] == 1920
    assert content["duration"] == 4_200_000  # 2.2s + 2.0s

    track_types = [t["type"] for t in content["tracks"]]
    assert track_types == ["video", "audio", "text"]

    video_segs = content["tracks"][0]["segments"]
    assert len(video_segs) == 2
    assert video_segs[0]["source_timerange"] == {"start": 1_000_000, "duration": 2_200_000}
    assert video_segs[0]["target_timerange"] == {"start": 0, "duration": 2_200_000}
    assert video_segs[1]["source_timerange"] == {"start": 5_000_000, "duration": 2_000_000}
    assert video_segs[1]["target_timerange"] == {"start": 2_200_000, "duration": 2_000_000}


@pytest.mark.asyncio
async def test_capcut_cloud_exporter_generates_stdraft_captions_and_sfx(tmp_path: Path) -> None:
    req, assets = _sample_request(tmp_path)
    exporter = CapCutCloudExporter(SimpleNamespace(), assets)  # type: ignore[arg-type]
    res = await exporter.export(req)

    assert res.target == "capcut_cloud"
    stdraft = json.loads(Path(res.artifacts["stdraft_payload"]).read_text(encoding="utf-8"))
    captions = json.loads(Path(res.artifacts["captions_json"]).read_text(encoding="utf-8"))
    sfx = json.loads(Path(res.artifacts["sfx_json"]).read_text(encoding="utf-8"))

    assert stdraft["mcp_endpoint"] == "https://www.capcut.com/api/external_mcp"
    assert len(captions) == 1
    assert [w["text"] for w in captions[0]["lines"][0]] == ["Ola", "mundo", "do", "Python"]
    assert len(sfx) == 1
    assert sfx[0]["name"] == "Whoosh Curto"


def test_exporter_factory_and_listing() -> None:
    targets = {item["target"] for item in list_exporters()}
    assert targets == {"clean_bundle", "capcut_local", "capcut_cloud"}
    for target in ("clean_bundle", "capcut_local", "capcut_cloud"):
        exp = create_exporter(target, SimpleNamespace(), _DummyAssetsManager({}))  # type: ignore[arg-type]
        assert exp.target == target

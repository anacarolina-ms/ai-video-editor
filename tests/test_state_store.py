"""Testes unitários para o StateStore SQLite (versionamento, checkpoints e fila de jobs)."""

from __future__ import annotations

from pathlib import Path

from core.state_store import StateStore
from models import CutSegment, EditPlan, Transcript, VideoMetadata


def test_state_store_project_versioning_and_undo(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    meta = VideoMetadata(width=1920, height=1080, duration=30.0)
    transcript = Transcript(duration=30.0, full_text="Olá mundo")

    store.create_project(
        project_id="proj_1",
        user_id=42,
        raw_video_path="C:/raw.mp4",
        metadata=meta,
        transcript=transcript,
    )

    plan_v1 = EditPlan(summary_pt="Versão 1", segments=[CutSegment(start=0.0, end=30.0)])
    plan_v2 = EditPlan(summary_pt="Versão 2", segments=[CutSegment(start=2.0, end=28.0)])

    assert store.save_plan_version("proj_1", "pedido 1", plan_v1) == 1
    assert store.save_plan_version("proj_1", "pedido 2", plan_v2) == 2
    assert store.count_plan_versions("proj_1") == 2

    loaded = store.get_active_project(42)
    assert loaded is not None
    assert loaded.current_plan is not None
    assert loaded.current_plan.summary_pt == "Versão 2"
    assert loaded.instruction_history == ["pedido 1", "pedido 2"]

    undone = store.undo_last_plan_version("proj_1")
    assert undone is not None
    ver, prev_plan = undone
    assert ver == 1
    assert prev_plan.summary_pt == "Versão 1"
    # Não permite desfazer além da v1
    assert store.undo_last_plan_version("proj_1") is None


def test_state_store_checkpoints_and_render_jobs(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    store.create_project(
        project_id="proj_2",
        user_id=99,
        raw_video_path="C:/raw2.mp4",
        metadata=VideoMetadata(width=1280, height=720, duration=15.0),
        transcript=Transcript(duration=15.0),
    )

    job_id = store.enqueue_render_job("proj_2", quality="final_4k", engine="remotion")
    store.update_render_job(job_id, status="COMPLETED", output_path="C:/final_4k.mp4")
    store.update_checkpoint("proj_2", stage="RENDERED_4K", final_4k_path="C:/final_4k.mp4")

    cp = store.get_project_checkpoint("proj_2")
    assert cp is not None
    assert cp["stage"] == "RENDERED_4K"
    assert cp["final_4k_path"] == "C:/final_4k.mp4"

    jobs = store.list_recent_jobs("proj_2")
    assert len(jobs) == 1
    assert jobs[0]["status"] == "COMPLETED"
    assert jobs[0]["engine"] == "remotion"

"""Persistência transacional em SQLite para projetos, versões de EditPlan, checkpoints e fila de jobs.

Substitui JSONs soltos em disco e locks em memória, sobrevivendo a reinícios do bot sem infra externa.
"""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Literal

from models import EditPlan, ProjectState, Transcript, VideoMetadata

ProjectStage = Literal[
    "INGESTED",
    "TRANSCRIBED",
    "PREVIEW_READY",
    "RENDERED_4K",
    "UPLOADED",
    "CANCELLED",
]

JobStatus = Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED", "CANCELLED"]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StateStore:
    """Armazenamento SQLite (WAL) para projetos, histórico de planos e fila de renderização."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    raw_video_path TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    transcript_json TEXT NOT NULL,
                    stage TEXT NOT NULL DEFAULT 'TRANSCRIBED',
                    latest_preview_path TEXT,
                    final_4k_path TEXT,
                    proxy_video_path TEXT,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_projects_user_active
                    ON projects(user_id, active, updated_at DESC);

                CREATE TABLE IF NOT EXISTS plan_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    instruction TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    stage TEXT NOT NULL DEFAULT 'full',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
                );

                CREATE UNIQUE INDEX IF NOT EXISTS idx_plan_versions_proj_ver
                    ON plan_versions(project_id, version);

                CREATE TABLE IF NOT EXISTS render_jobs (
                    job_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    quality TEXT NOT NULL,
                    engine TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'QUEUED',
                    output_path TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
                );
                """
            )
            self._migrate_schema(conn)

    @staticmethod
    def _migrate_schema(conn: sqlite3.Connection) -> None:
        """Migração idempotente para bancos SQLite criados na v1."""
        proj_cols = {row["name"] for row in conn.execute("PRAGMA table_info(projects)").fetchall()}
        if "proxy_video_path" not in proj_cols:
            conn.execute("ALTER TABLE projects ADD COLUMN proxy_video_path TEXT")

        plan_cols = {row["name"] for row in conn.execute("PRAGMA table_info(plan_versions)").fetchall()}
        if "stage" not in plan_cols:
            conn.execute("ALTER TABLE plan_versions ADD COLUMN stage TEXT NOT NULL DEFAULT 'full'")

    # ------------------------------------------------------------------
    # Projetos e checkpoints
    # ------------------------------------------------------------------

    def create_project(
        self,
        *,
        project_id: str,
        user_id: int,
        raw_video_path: str,
        metadata: VideoMetadata,
        transcript: Transcript,
    ) -> ProjectState:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "UPDATE projects SET active = 0, updated_at = ? WHERE user_id = ? AND active = 1",
                (now, user_id),
            )
            conn.execute(
                """
                INSERT INTO projects (
                    project_id, user_id, raw_video_path, metadata_json, transcript_json,
                    stage, active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'TRANSCRIBED', 1, ?, ?)
                """,
                (
                    project_id,
                    user_id,
                    raw_video_path,
                    metadata.model_dump_json(),
                    transcript.model_dump_json(),
                    now,
                    now,
                ),
            )
        return ProjectState(
            project_id=project_id,
            user_id=user_id,
            raw_video_path=raw_video_path,
            metadata=metadata,
            transcript=transcript,
        )

    def get_active_project(self, user_id: int) -> ProjectState | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM projects
                WHERE user_id = ? AND active = 1
                ORDER BY updated_at DESC LIMIT 1
                """,
                (user_id,),
            ).fetchone()
            if not row:
                return None

            plans = conn.execute(
                """
                SELECT instruction, plan_json FROM plan_versions
                WHERE project_id = ?
                ORDER BY version ASC
                """,
                (row["project_id"],),
            ).fetchall()

        current_plan = EditPlan.model_validate_json(plans[-1]["plan_json"]) if plans else None
        history = [r["instruction"] for r in plans]

        return ProjectState(
            project_id=row["project_id"],
            user_id=row["user_id"],
            raw_video_path=row["raw_video_path"],
            metadata=VideoMetadata.model_validate_json(row["metadata_json"]),
            transcript=Transcript.model_validate_json(row["transcript_json"]),
            current_plan=current_plan,
            latest_preview_path=row["latest_preview_path"],
            proxy_video_path=row["proxy_video_path"],
            instruction_history=history,
        )

    def get_project_by_id(self, project_id: str) -> ProjectState | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE project_id = ? LIMIT 1",
                (project_id,),
            ).fetchone()
            if not row:
                return None

            plans = conn.execute(
                """
                SELECT instruction, plan_json FROM plan_versions
                WHERE project_id = ?
                ORDER BY version ASC
                """,
                (row["project_id"],),
            ).fetchall()

        current_plan = EditPlan.model_validate_json(plans[-1]["plan_json"]) if plans else None
        history = [r["instruction"] for r in plans]

        return ProjectState(
            project_id=row["project_id"],
            user_id=row["user_id"],
            raw_video_path=row["raw_video_path"],
            metadata=VideoMetadata.model_validate_json(row["metadata_json"]),
            transcript=Transcript.model_validate_json(row["transcript_json"]),
            current_plan=current_plan,
            latest_preview_path=row["latest_preview_path"],
            proxy_video_path=row["proxy_video_path"],
            instruction_history=history,
        )

    def list_recent_projects(self, limit: int = 20, *, include_cancelled: bool = False) -> list[dict[str, object]]:
        where_clause = "" if include_cancelled else "WHERE p.stage != 'CANCELLED'"
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT p.project_id, p.user_id, p.raw_video_path, p.stage, p.active,
                       p.latest_preview_path, p.final_4k_path, p.proxy_video_path,
                       p.created_at, p.updated_at,
                       (SELECT COUNT(*) FROM plan_versions pv WHERE pv.project_id = p.project_id) AS version_count
                FROM projects p
                {where_clause}
                ORDER BY p.active DESC, p.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def update_proxy_path(self, project_id: str, proxy_video_path: str) -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "UPDATE projects SET proxy_video_path = ?, updated_at = ? WHERE project_id = ?",
                (proxy_video_path, now, project_id),
            )

    def update_checkpoint(
        self,
        project_id: str,
        *,
        stage: ProjectStage,
        latest_preview_path: str | None = None,
        final_4k_path: str | None = None,
    ) -> None:
        now = _utc_now()
        with self._connect() as conn:
            updates = ["stage = ?", "updated_at = ?"]
            params: list[object] = [stage, now]
            if latest_preview_path is not None:
                updates.append("latest_preview_path = ?")
                params.append(latest_preview_path)
            if final_4k_path is not None:
                updates.append("final_4k_path = ?")
                params.append(final_4k_path)
            params.append(project_id)
            conn.execute(f"UPDATE projects SET {', '.join(updates)} WHERE project_id = ?", params)

    def get_project_checkpoint(self, project_id: str) -> dict[str, str | None] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT stage, latest_preview_path, final_4k_path FROM projects WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "stage": row["stage"],
                "latest_preview_path": row["latest_preview_path"],
                "final_4k_path": row["final_4k_path"],
            }

    def close_active_project(self, user_id: int, *, stage: ProjectStage = "CANCELLED") -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "UPDATE projects SET active = 0, stage = ?, updated_at = ? WHERE user_id = ? AND active = 1",
                (stage, now, user_id),
            )

    # ------------------------------------------------------------------
    # Versionamento de EditPlan (suporte a /desfazer)
    # ------------------------------------------------------------------

    def save_plan_version(
        self,
        project_id: str,
        instruction: str,
        plan: EditPlan,
        *,
        stage: str = "full",
    ) -> int:
        now = _utc_now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS max_v FROM plan_versions WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            next_v = int(row["max_v"]) + 1
            conn.execute(
                """
                INSERT INTO plan_versions (project_id, version, instruction, plan_json, stage, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (project_id, next_v, instruction, plan.model_dump_json(), stage, now),
            )
            conn.execute("UPDATE projects SET updated_at = ? WHERE project_id = ?", (now, project_id))
            return next_v

    def list_plan_versions(self, project_id: str) -> list[dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT version, instruction, stage, created_at
                FROM plan_versions
                WHERE project_id = ?
                ORDER BY version ASC
                """,
                (project_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def undo_last_plan_version(self, project_id: str) -> tuple[int, EditPlan] | None:
        """Remove a última versão do EditPlan e retorna (versão_anterior, EditPlan) se existir."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, version, plan_json FROM plan_versions
                WHERE project_id = ?
                ORDER BY version DESC LIMIT 2
                """,
                (project_id,),
            ).fetchall()
            if len(rows) < 2:
                return None
            latest_id = rows[0]["id"]
            prev_version = int(rows[1]["version"])
            prev_plan = EditPlan.model_validate_json(rows[1]["plan_json"])
            conn.execute("DELETE FROM plan_versions WHERE id = ?", (latest_id,))
            conn.execute("UPDATE projects SET updated_at = ? WHERE project_id = ?", (_utc_now(), project_id))
            return prev_version, prev_plan

    def count_plan_versions(self, project_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM plan_versions WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def reset_project_plans(self, project_id: str) -> None:
        """Limpa todas as versões do EditPlan mantendo vídeo bruto e transcrição intactos."""
        now = _utc_now()
        with self._connect() as conn:
            conn.execute("DELETE FROM plan_versions WHERE project_id = ?", (project_id,))
            conn.execute(
                """
                UPDATE projects
                SET stage = 'TRANSCRIBED', latest_preview_path = NULL, final_4k_path = NULL, updated_at = ?
                WHERE project_id = ?
                """,
                (now, project_id),
            )

    # ------------------------------------------------------------------
    # Fila de jobs de renderização (FIFO + auditoria)
    # ------------------------------------------------------------------

    def enqueue_render_job(self, project_id: str, *, quality: str, engine: str) -> str:
        job_id = uuid.uuid4().hex[:12]
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO render_jobs (job_id, project_id, quality, engine, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'QUEUED', ?, ?)
                """,
                (job_id, project_id, quality, engine, now, now),
            )
        return job_id

    def update_render_job(
        self,
        job_id: str,
        *,
        status: JobStatus,
        engine: str | None = None,
        output_path: str | None = None,
        error_message: str | None = None,
    ) -> None:
        now = _utc_now()
        with self._connect() as conn:
            updates = ["status = ?", "updated_at = ?"]
            params: list[object] = [status, now]
            if engine is not None:
                updates.append("engine = ?")
                params.append(engine)
            if output_path is not None:
                updates.append("output_path = ?")
                params.append(output_path)
            if error_message is not None:
                updates.append("error_message = ?")
                params.append(error_message)
            params.append(job_id)
            conn.execute(f"UPDATE render_jobs SET {', '.join(updates)} WHERE job_id = ?", params)

    def list_recent_jobs(self, project_id: str) -> list[dict[str, str | None]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT job_id, quality, engine, status, output_path, error_message
                FROM render_jobs
                WHERE project_id = ?
                ORDER BY created_at ASC
                """,
                (project_id,),
            ).fetchall()
            return [dict(r) for r in rows]

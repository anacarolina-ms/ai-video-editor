import type { MainVideoProps } from "@remotion-src/types";

export interface WordItem {
  word: string;
  start: number;
  end: number;
}

export interface CutSegmentItem {
  start: number;
  end: number;
  reason?: string;
  zoom?: number;
  camera_motion?: "none" | "snap_zoom" | "slow_push_in";
}

export interface SubtitleReplacementItem {
  wrong: string;
  correct: string;
}

export type AccentColorId =
  | "soft_pink"
  | "lime"
  | "olive"
  | "pink"
  | "blue"
  | "yellow"
  | "orange"
  | "purple"
  | "white";

export type ColorGradePresetId =
  | "none"
  | "clean_lofi"
  | "warm_film"
  | "cool_editorial"
  | "vibrant_pop"
  | "moody_contrast"
  | "bw_editorial";

export interface EditPlanData {
  summary_pt: string;
  segments: CutSegmentItem[];
  subtitle_replacements?: SubtitleReplacementItem[];
  subtitles: {
    enabled: boolean;
    style:
      | "reels_yellow"
      | "reels_white"
      | "minimal_bottom"
      | "word_by_word_thin"
      | "above_video_centered"
      | "none";
    font_name: string;
    accent_color: AccentColorId;
    text_case: "default" | "uppercase" | "lowercase" | "sentence";
    outline: boolean;
    highlight_active_word: boolean;
    max_words_per_line: number;
    font_scale: number;
  };
  framing: {
    aspect_ratio: "original" | "16:9" | "9:16";
    crop_mode: "center" | "left" | "right";
    zoom: number;
    alternate_cut_zoom: boolean;
  };
  framed_card: {
    enabled: boolean;
    background_preset: string;
    background_hex: string | null;
    card_aspect: string;
    card_width_ratio: number;
    card_radius: number;
    top_headline: string;
    bottom_tagline: string;
    text_color: "white" | "black";
    font_name: string;
  };
  color_grade: {
    preset: ColorGradePresetId;
    film_grain_35mm: boolean;
  };
  audio_polish: {
    warm_voice_eq: boolean;
    smooth_compressor: boolean;
  };
  intro_card: {
    enabled: boolean;
    style: string;
    text: string;
    sound_style: string;
    duration: number;
    show_watermark: boolean;
    watermark_sfx_asset_id?: string | null;
  };
  text_overlays: Array<Record<string, unknown>>;
  motion_cues: Array<Record<string, unknown>>;
  camera_cues: Array<Record<string, unknown>>;
  retro_windows: Array<Record<string, unknown>>;
  audio_cues: Array<Record<string, unknown>>;
  visual_cues: Array<Record<string, unknown>>;
  media_grids: Array<Record<string, unknown>>;
  framed_card_overrides?: Array<Record<string, unknown>>;
  subtitle_overrides?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface PlanVersionEntry {
  version: number;
  instruction: string;
  stage: string;
  created_at: string;
}

export interface ProjectSummary {
  project_id: string;
  stage: string;
  active: number;
  version_count: number;
  updated_at: string;
}

export interface ProjectDetail {
  project_id: string;
  proxy_ready: boolean;
  metadata: {
    width: number;
    height: number;
    duration: number;
    fps: number;
    has_audio: boolean;
  };
  words: WordItem[];
  hesitation_indices: number[];
  plan: EditPlanData;
  has_saved_plan: boolean;
  versions: PlanVersionEntry[];
  remotion_props: MainVideoProps | Record<string, never>;
}

export interface StageSpecItem {
  id: string;
  title_pt: string;
  description_pt: string;
  default_instruction: string;
}

export interface CatalogAssetItem {
  asset_id: string;
  name: string;
  category: "sfx" | "bgm" | "overlay" | "image" | "font";
  folder_name: string;
  duration: number | null;
}

export interface ExporterSpecItem {
  target: "clean_bundle" | "capcut_local" | "capcut_cloud";
  label_pt: string;
  description_pt: string;
}

const TOKEN_STORAGE_KEY = "ai_editor_studio_token";

export function getAccessToken(): string {
  const params = new URLSearchParams(window.location.search);
  const urlToken = params.get("token");
  if (urlToken) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, urlToken);
    return urlToken;
  }
  return sessionStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

export function setAccessToken(token: string): void {
  if (token.trim()) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, token.trim());
  } else {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function getAssetMediaUrl(assetId: string): string {
  const token = getAccessToken();
  const base = `/api/assets/${encodeURIComponent(assetId)}/file`;
  return token ? `${base}?token=${encodeURIComponent(token)}` : base;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getAccessToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["X-Studio-Token"] = token;
  }
  const resp = await fetch(path, { ...init, headers });
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({ detail: resp.statusText }));
    const detail = Array.isArray(body.detail)
      ? body.detail
          .map((item: { loc?: unknown[]; msg?: string }) =>
            `${(item.loc || []).join(".")}: ${item.msg || "inválido"}`
          )
          .join(" | ")
      : body.detail;
    throw new Error(detail || `Erro HTTP ${resp.status}`);
  }
  return (await resp.json()) as T;
}

export const studioApi = {
  getMeta: () =>
    apiFetch<{ stages: StageSpecItem[]; exporters: ExporterSpecItem[]; studio_url: string }>("/api/meta"),

  getEditPlanSchema: () => apiFetch<Record<string, unknown>>("/api/schema/edit-plan"),

  listAssets: (category?: string) =>
    apiFetch<{ assets: CatalogAssetItem[] }>(
      category ? `/api/assets?category=${encodeURIComponent(category)}` : "/api/assets"
    ),

  uploadAsset: async (file: File, backupToDrive = true) => {
    const token = getAccessToken();
    const form = new FormData();
    form.append("file", file);
    form.append("backup_to_drive", backupToDrive ? "true" : "false");
    const headers: Record<string, string> = {};
    if (token) {
      headers["X-Studio-Token"] = token;
    }
    const resp = await fetch("/api/assets/upload", {
      method: "POST",
      headers,
      body: form,
    });
    if (!resp.ok) {
      const body = await resp.json().catch(() => ({ detail: resp.statusText }));
      throw new Error(body.detail || `Erro HTTP ${resp.status}`);
    }
    return (await resp.json()) as {
      asset: CatalogAssetItem;
      drive_backup_queued: boolean;
    };
  },

  listProjects: () => apiFetch<{ projects: ProjectSummary[] }>("/api/projects"),

  getProject: (projectId: string) => apiFetch<ProjectDetail>(`/api/projects/${projectId}`),

  buildProxy: (projectId: string) =>
    apiFetch<{ proxy_video_path: string; remotion_props: MainVideoProps }>(
      `/api/projects/${projectId}/proxy`,
      { method: "POST" }
    ),

  savePlan: (projectId: string, plan: EditPlanData, instruction: string, stage = "manual") =>
    apiFetch<{
      version: number;
      plan: EditPlanData;
      versions: PlanVersionEntry[];
      remotion_props: MainVideoProps;
    }>(`/api/projects/${projectId}/plan`, {
      method: "PUT",
      body: JSON.stringify({ plan, instruction, stage }),
    }),

  undoPlan: (projectId: string) =>
    apiFetch<{
      version: number;
      plan: EditPlanData;
      versions: PlanVersionEntry[];
      remotion_props: MainVideoProps;
    }>(`/api/projects/${projectId}/undo`, { method: "POST" }),

  runStage: (projectId: string, stage: string, instruction: string) =>
    apiFetch<{
      stage: string;
      version: number;
      plan: EditPlanData;
      versions: PlanVersionEntry[];
      remotion_props: MainVideoProps;
    }>(`/api/projects/${projectId}/stage/${stage}`, {
      method: "POST",
      body: JSON.stringify({ instruction }),
    }),

  exportProject: (projectId: string, target: "clean_bundle" | "capcut_local" | "capcut_cloud") =>
    apiFetch<{
      target: string;
      output_dir: string;
      primary_path: string;
      instructions_pt: string;
      warnings: string[];
    }>(`/api/projects/${projectId}/export`, {
      method: "POST",
      body: JSON.stringify({ target }),
    }),

  renderProject: (projectId: string, quality: "preview_720p" | "final_4k") =>
    apiFetch<{
      job_id: string;
      engine_used: string;
      output_path: string;
      used_fallback: boolean;
    }>(`/api/projects/${projectId}/render`, {
      method: "POST",
      body: JSON.stringify({ quality }),
    }),

  sendPreviewToTelegram: (projectId: string, forceRender = true) =>
    apiFetch<{
      sent: boolean;
      chat_id: number;
      preview_path: string;
      size_mb: number;
    }>(`/api/projects/${projectId}/send-telegram`, {
      method: "POST",
      body: JSON.stringify({ force_render: forceRender }),
    }),
};

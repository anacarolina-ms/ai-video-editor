export interface LibraryDropPayload {
  kind:
    | "asset"
    | "camera"
    | "text"
    | "retro"
    | "motion"
    | "framed_card"
    | "subtitle_override"
    | "media_grid";
  label: string;
  data: Record<string, unknown>;
}

export const LIBRARY_MIME_TYPE = "application/x-ai-editor-item";

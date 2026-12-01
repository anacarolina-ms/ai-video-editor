import React, { useEffect, useMemo, useRef, useState } from "react";
import { type CatalogAssetItem, type EditPlanData, getAssetMediaUrl, studioApi } from "../api";
import { Badge, Button, IconClose, IconPlay, IconPlus, IconStop, IconUpload } from "../design-system";

const GridThumb: React.FC<{ assetId: string; alt: string }> = ({ assetId, alt }) => {
  const [isVideo, setIsVideo] = useState(false);
  const url = getAssetMediaUrl(assetId);
  if (isVideo) {
    return <video src={url} className="ds-grid-thumb" muted playsInline preload="metadata" />;
  }
  return <img src={url} alt={alt} loading="lazy" className="ds-grid-thumb" onError={() => setIsVideo(true)} />;
};

export type InspectorSelection =
  | {
      kind: "cue";
      collection:
        | "visual_cues"
        | "media_grids"
        | "retro_windows"
        | "motion_cues"
        | "text_overlays"
        | "framed_card_overrides"
        | "subtitle_overrides"
        | "camera_cues"
        | "audio_cues";
      index: number;
    }
  | { kind: "global_framed_card" }
  | { kind: "global_subtitles" };

export interface TimelineInspectorProps {
  plan: EditPlanData;
  selection: InspectorSelection;
  catalogAssets: CatalogAssetItem[];
  onUpdateCue: (
    collection: Extract<InspectorSelection, { kind: "cue" }>["collection"],
    index: number,
    patch: Record<string, unknown>
  ) => void;
  onUpdateGlobalFramedCard: (patch: Partial<EditPlanData["framed_card"]>) => void;
  onAddFramedCardOverride: () => void;
  onUpdateGlobalSubtitles: (patch: Partial<EditPlanData["subtitles"]>) => void;
  onAddSubtitleOverride: () => void;
  onCatalogUpdated?: () => void;
  onClose: () => void;
}

const ACCENT_OPTIONS = ["soft_pink", "lime", "olive", "pink", "blue", "yellow", "orange", "purple", "white"];
const CARD_BG_OPTIONS = [
  { id: "soft_pink", label: "Soft Pink (#E89EB8)" },
  { id: "lime", label: "Lime (#89F336)" },
  { id: "olive", label: "Olive (#3D4127)" },
  { id: "white", label: "Branco Puro (#FFFFFF)" },
  { id: "black", label: "Preto Puro (#000000)" },
  { id: "cream", label: "Creme Claro (#FAF5EE)" },
  { id: "charcoal", label: "Preto Carvão (#141418)" },
  { id: "hot_pink", label: "Hot Pink (#FF007F)" },
  { id: "magenta", label: "Magenta (#E1007A)" },
  { id: "electric_purple", label: "Roxo Elétrico (#7B2CBF)" },
  { id: "cobalt_blue", label: "Azul Cobalto (#2563EB)" },
  { id: "sun_orange", label: "Laranja (#FF5E1A)" },
  { id: "acid_yellow", label: "Amarelo (#FFE15D)" },
];

export const TimelineInspector: React.FC<TimelineInspectorProps> = ({
  plan,
  selection,
  catalogAssets,
  onUpdateCue,
  onUpdateGlobalFramedCard,
  onAddFramedCardOverride,
  onUpdateGlobalSubtitles,
  onAddSubtitleOverride,
  onCatalogUpdated,
  onClose,
}) => {
  const [newGridAssetId, setNewGridAssetId] = useState("");
  const [uploadingGrid, setUploadingGrid] = useState(false);
  const [playingAudio, setPlayingAudio] = useState(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const gridFileInputRef = useRef<HTMLInputElement | null>(null);

  const assetNameMap = useMemo(() => {
    const map = new Map<string, string>();
    catalogAssets.forEach((a) => map.set(a.asset_id, a.name));
    return map;
  }, [catalogAssets]);

  const visualAssets = useMemo(
    () => catalogAssets.filter((a) => a.category === "image" || a.category === "overlay"),
    [catalogAssets]
  );

  const audioAssets = useMemo(
    () => catalogAssets.filter((a) => a.category === "sfx" || a.category === "bgm"),
    [catalogAssets]
  );

  useEffect(() => {
    return () => {
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
    };
  }, [selection]);

  const togglePreviewAudio = (assetId: string) => {
    if (playingAudio && audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
      setPlayingAudio(false);
      return;
    }
    if (audioRef.current) audioRef.current.pause();
    const audio = new Audio(getAssetMediaUrl(assetId));
    audio.onended = () => setPlayingAudio(false);
    audio.onerror = () => setPlayingAudio(false);
    audio.play().catch(() => setPlayingAudio(false));
    audioRef.current = audio;
    setPlayingAudio(true);
  };

  if (selection.kind === "global_framed_card") {
    const fc = plan.framed_card;
    return (
      <div className="ds-tl-inspector">
        <div className="ds-actions-row" style={{ justifyContent: "space-between", marginBottom: "8px" }}>
          <div className="ds-actions-row">
            <Badge tone="pink">Framed Card Base (Vídeo todo)</Badge>
            <Button size="sm" variant="primary" onClick={onAddFramedCardOverride}>
              + Novo trecho de Card na agulha
            </Button>
          </div>
          <Button size="sm" variant="ghost" onClick={onClose} aria-label="Fechar inspetor">
            <IconClose />
          </Button>
        </div>
        <div className="ds-form-grid">
          <div className="ds-field">
            <label className="ds-label">Título superior (top_headline)</label>
            <input
              className="ds-input"
              value={fc.top_headline || ""}
              onChange={(e) => onUpdateGlobalFramedCard({ top_headline: e.target.value })}
              placeholder="Ex: Como aprendi a programar"
            />
          </div>
          <div className="ds-field">
            <label className="ds-label">Subtítulo inferior (bottom_tagline)</label>
            <input
              className="ds-input"
              value={fc.bottom_tagline || ""}
              onChange={(e) => onUpdateGlobalFramedCard({ bottom_tagline: e.target.value })}
              placeholder="Opcional"
            />
          </div>
          <div className="ds-field">
            <label className="ds-label">Formato do Card</label>
            <select
              className="ds-select"
              value={fc.card_aspect}
              onChange={(e) => onUpdateGlobalFramedCard({ card_aspect: e.target.value })}
            >
              <option value="bottom_3x4">3:4 na base (bottom_3x4)</option>
              <option value="portrait_card">Card Retrato (portrait_card)</option>
              <option value="widescreen_16x9">16:9 Cinema (widescreen_16x9)</option>
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Fundo</label>
            <select
              className="ds-select"
              value={fc.background_preset}
              onChange={(e) =>
                onUpdateGlobalFramedCard({ background_preset: e.target.value, background_hex: null })
              }
            >
              {CARD_BG_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Cor do texto</label>
            <select
              className="ds-select"
              value={fc.text_color || "white"}
              onChange={(e) =>
                onUpdateGlobalFramedCard({ text_color: e.target.value as "white" | "black" })
              }
            >
              <option value="white">Branco</option>
              <option value="black">Preto</option>
            </select>
          </div>
        </div>
      </div>
    );
  }

  if (selection.kind === "global_subtitles") {
    const sub = plan.subtitles;
    return (
      <div className="ds-tl-inspector">
        <div className="ds-actions-row" style={{ justifyContent: "space-between", marginBottom: "8px" }}>
          <div className="ds-actions-row">
            <Badge tone="pink">Legenda Base (Vídeo todo)</Badge>
            <Button size="sm" variant="primary" onClick={onAddSubtitleOverride}>
              + Novo estilo de legenda na agulha
            </Button>
          </div>
          <Button size="sm" variant="ghost" onClick={onClose} aria-label="Fechar inspetor">
            <IconClose />
          </Button>
        </div>
        <div className="ds-form-grid">
          <div className="ds-field">
            <label className="ds-label">Estilo da Legenda</label>
            <select
              className="ds-select"
              value={sub.style}
              onChange={(e) =>
                onUpdateGlobalSubtitles({
                  style: e.target.value as EditPlanData["subtitles"]["style"],
                })
              }
            >
              <option value="above_video_centered">Acima do vídeo (3:4)</option>
              <option value="reels_white">Reels White</option>
              <option value="reels_yellow">Reels Yellow</option>
              <option value="minimal_bottom">Minimal Bottom</option>
              <option value="word_by_word_thin">Word by Word Thin</option>
              <option value="none">Sem legenda</option>
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Cor de destaque</label>
            <select
              className="ds-select"
              value={sub.accent_color}
              onChange={(e) =>
                onUpdateGlobalSubtitles({
                  accent_color: e.target.value as EditPlanData["subtitles"]["accent_color"],
                })
              }
            >
              {ACCENT_OPTIONS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Caixa das letras</label>
            <select
              className="ds-select"
              value={sub.text_case}
              onChange={(e) =>
                onUpdateGlobalSubtitles({
                  text_case: e.target.value as EditPlanData["subtitles"]["text_case"],
                })
              }
            >
              <option value="default">Padrão do estilo</option>
              <option value="uppercase">MAIÚSCULO</option>
              <option value="lowercase">minúsculo</option>
              <option value="sentence">Natural (Sentence)</option>
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Tamanho ({Math.round((sub.font_scale || 1) * 100)}%)</label>
            <input
              type="range"
              min={0.7}
              max={1.6}
              step={0.05}
              value={sub.font_scale || 1}
              onChange={(e) => onUpdateGlobalSubtitles({ font_scale: Number(e.target.value) })}
            />
          </div>
          <div className="ds-field">
            <label className="ds-label">Palavras por linha ({sub.max_words_per_line})</label>
            <input
              type="range"
              min={1}
              max={12}
              step={1}
              value={sub.max_words_per_line || 4}
              onChange={(e) => onUpdateGlobalSubtitles({ max_words_per_line: Number(e.target.value) })}
            />
          </div>
          <div className="ds-field" style={{ justifyContent: "flex-end", gap: "6px" }}>
            <label className="ds-actions-row" style={{ fontSize: "0.8rem", cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={sub.highlight_active_word}
                onChange={(e) => onUpdateGlobalSubtitles({ highlight_active_word: e.target.checked })}
              />
              Destacar palavra falada
            </label>
            <label className="ds-actions-row" style={{ fontSize: "0.8rem", cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={sub.outline}
                onChange={(e) => onUpdateGlobalSubtitles({ outline: e.target.checked })}
              />
              Contorno preto
            </label>
          </div>
        </div>
      </div>
    );
  }

  const list = (plan[selection.collection] as Array<Record<string, unknown>>) || [];
  const item = list[selection.index];
  if (!item) return null;

  const patch = (next: Record<string, unknown>) =>
    onUpdateCue(selection.collection, selection.index, next);

  return (
    <div className="ds-tl-inspector">
      <div className="ds-actions-row" style={{ justifyContent: "space-between", marginBottom: "8px" }}>
        <div className="ds-actions-row">
          <Badge tone="pink">{selection.collection}</Badge>
          <span className="ds-muted" style={{ fontSize: "0.75rem" }}>
            {Number(item.start ?? 0).toFixed(2)}s
            {typeof item.end === "number" ? ` – ${item.end.toFixed(2)}s` : ""}
          </span>
          {selection.collection === "framed_card_overrides" && (
            <Button size="sm" variant="primary" onClick={onAddFramedCardOverride}>
              + Outro trecho de Card
            </Button>
          )}
          {selection.collection === "subtitle_overrides" && (
            <Button size="sm" variant="primary" onClick={onAddSubtitleOverride}>
              + Outro estilo de Legenda
            </Button>
          )}
        </div>
        <Button size="sm" variant="ghost" onClick={onClose}>
          Fechar
        </Button>
      </div>

      {/* FRAMED CARD OVERRIDE */}
      {selection.collection === "framed_card_overrides" && (
        <div className="ds-form-grid">
          <div className="ds-field">
            <label className="ds-label">Título superior (top_headline)</label>
            <input
              className="ds-input"
              value={String(item.top_headline ?? "")}
              onChange={(e) => patch({ top_headline: e.target.value || null })}
              placeholder="Ex: Parte 2"
            />
          </div>
          <div className="ds-field">
            <label className="ds-label">Subtítulo inferior (bottom_tagline)</label>
            <input
              className="ds-input"
              value={String(item.bottom_tagline ?? "")}
              onChange={(e) => patch({ bottom_tagline: e.target.value || null })}
              placeholder="Opcional"
            />
          </div>
          <div className="ds-field">
            <label className="ds-label">Formato do Card</label>
            <select
              className="ds-select"
              value={String(item.card_aspect ?? "bottom_3x4")}
              onChange={(e) => patch({ card_aspect: e.target.value })}
            >
              <option value="bottom_3x4">3:4 na base</option>
              <option value="portrait_card">Card Retrato</option>
              <option value="widescreen_16x9">16:9 Cinema</option>
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Fundo</label>
            <select
              className="ds-select"
              value={String(item.background_preset ?? "soft_pink")}
              onChange={(e) => patch({ background_preset: e.target.value, background_hex: null })}
            >
              {CARD_BG_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Cor do texto</label>
            <select
              className="ds-select"
              value={String(item.text_color ?? "black")}
              onChange={(e) => patch({ text_color: e.target.value })}
            >
              <option value="black">Preto</option>
              <option value="white">Branco</option>
            </select>
          </div>
          <div className="ds-field" style={{ justifyContent: "flex-end" }}>
            <label className="ds-actions-row" style={{ fontSize: "0.82rem", cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={item.enabled !== false}
                onChange={(e) => patch({ enabled: e.target.checked })}
              />
              Card ativo neste trecho
            </label>
          </div>
        </div>
      )}

      {/* MEDIA GRID */}
      {selection.collection === "media_grids" && (
        <div className="ds-field" style={{ gap: "10px" }}>
          <div className="ds-field">
            <label className="ds-label">
              Fotos / Vídeos no Grid ({Array.isArray(item.asset_ids) ? item.asset_ids.length : 0} / 9)
            </label>
            <div className="ds-actions-row" style={{ flexWrap: "wrap", gap: "6px" }}>
              {((item.asset_ids as string[]) || []).map((aid, idx) => (
                <span key={`${aid}-${idx}`} className="ds-grid-asset-chip">
                  <GridThumb assetId={aid} alt={assetNameMap.get(aid) || aid} />
                  <span>{assetNameMap.get(aid) || aid}</span>
                  {((item.asset_ids as string[]) || []).length > 1 && (
                    <button
                      type="button"
                      className="ds-grid-asset-remove"
                      onClick={() => {
                        const next = ((item.asset_ids as string[]) || []).filter((_, i) => i !== idx);
                        patch({ asset_ids: next });
                      }}
                      title="Remover mídia do grid"
                    >
                      <IconClose size={12} />
                    </button>
                  )}
                </span>
              ))}
            </div>
          </div>

          <div className="ds-actions-row" style={{ flexWrap: "wrap" }}>
            <select
              className="ds-select"
              style={{ flex: "1 1 200px" }}
              value={newGridAssetId}
              onChange={(e) => setNewGridAssetId(e.target.value)}
            >
              <option value="">Escolha uma foto/GIF/vídeo do catálogo...</option>
              {visualAssets.map((a) => (
                <option key={a.asset_id} value={a.asset_id}>
                  [{a.category}] {a.name}
                </option>
              ))}
            </select>
            <Button
              size="sm"
              variant="primary"
              disabled={!newGridAssetId || ((item.asset_ids as string[]) || []).length >= 9}
              onClick={() => {
                if (!newGridAssetId) return;
                const current = (item.asset_ids as string[]) || [];
                patch({ asset_ids: [...current, newGridAssetId] });
                setNewGridAssetId("");
              }}
            >
              <IconPlus size={13} /> Catálogo
            </Button>
            <input
              ref={gridFileInputRef}
              type="file"
              multiple
              accept=".png,.jpg,.jpeg,.webp,.gif,.mp4,.mov,.webm"
              className="sr-only"
              onChange={async (e) => {
                const files = e.target.files;
                if (!files || files.length === 0) return;
                setUploadingGrid(true);
                try {
                  const current = (item.asset_ids as string[]) || [];
                  const uploadedIds: string[] = [];
                  for (const file of Array.from(files)) {
                    if (current.length + uploadedIds.length >= 9) break;
                    const res = await studioApi.uploadAsset(file, true);
                    uploadedIds.push(res.asset.asset_id);
                  }
                  if (uploadedIds.length > 0) {
                    patch({ asset_ids: [...current, ...uploadedIds] });
                    onCatalogUpdated?.();
                  }
                } finally {
                  setUploadingGrid(false);
                  e.target.value = "";
                }
              }}
            />
            <Button
              size="sm"
              variant="pink"
              disabled={uploadingGrid || ((item.asset_ids as string[]) || []).length >= 9}
              onClick={() => gridFileInputRef.current?.click()}
              title="Importar imagens, GIFs ou vídeos direto do computador para este Grid (com backup no Drive)"
            >
              <IconUpload /> {uploadingGrid ? "Enviando..." : "Importar do PC"}
            </Button>
          </div>

          <div className="ds-form-grid">
            <div className="ds-field">
              <label className="ds-label">Colunas</label>
              <select
                className="ds-select"
                value={Number(item.columns ?? 2)}
                onChange={(e) => patch({ columns: Number(e.target.value) })}
              >
                <option value={1}>1 coluna</option>
                <option value={2}>2 colunas</option>
                <option value={3}>3 colunas</option>
              </select>
            </div>
            <div className="ds-field">
              <label className="ds-label">Linhas</label>
              <select
                className="ds-select"
                value={Number(item.rows ?? 2)}
                onChange={(e) => patch({ rows: Number(e.target.value) })}
              >
                <option value={1}>1 linha</option>
                <option value={2}>2 linhas</option>
                <option value={3}>3 linhas</option>
              </select>
            </div>
            <div className="ds-field">
              <label className="ds-label">Posição</label>
              <select
                className="ds-select"
                value={String(item.position ?? "center")}
                onChange={(e) => patch({ position: e.target.value })}
              >
                <option value="center">Centro</option>
                <option value="above_video">Acima do vídeo</option>
                <option value="below_video">Abaixo do vídeo</option>
                <option value="top">Topo</option>
                <option value="bottom">Base</option>
              </select>
            </div>
            <div className="ds-field">
              <label className="ds-label">Tamanho ({Math.round(Number(item.scale_ratio ?? 0.84) * 100)}%)</label>
              <input
                type="range"
                min={0.35}
                max={0.96}
                step={0.02}
                value={Number(item.scale_ratio ?? 0.84)}
                onChange={(e) => patch({ scale_ratio: Number(e.target.value) })}
              />
            </div>
          </div>
        </div>
      )}

      {/* TEXT OVERLAY */}
      {selection.collection === "text_overlays" && (
        <div className="ds-form-grid">
          <div className="ds-field">
            <label className="ds-label">Texto</label>
            <input
              className="ds-input"
              value={String(item.text ?? "")}
              onChange={(e) => patch({ text: e.target.value })}
            />
          </div>
          <div className="ds-field">
            <label className="ds-label">Posição</label>
            <select
              className="ds-select"
              value={String(item.position ?? "center")}
              onChange={(e) => patch({ position: e.target.value })}
            >
              <option value="top">Topo</option>
              <option value="top_left">Topo Esquerdo</option>
              <option value="top_right">Topo Direito</option>
              <option value="center">Centro</option>
              <option value="bottom">Base</option>
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Cor</label>
            <select
              className="ds-select"
              value={String(item.accent_color ?? "soft_pink")}
              onChange={(e) => patch({ accent_color: e.target.value })}
            >
              {ACCENT_OPTIONS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}

      {/* VISUAL CUE (MEME / GIF / OVERLAY) */}
      {selection.collection === "visual_cues" && (
        <div className="ds-form-grid">
          <div className="ds-field">
            <label className="ds-label">Mídia (Meme / GIF / Imagem)</label>
            <select
              className="ds-select"
              value={String(item.asset_id ?? "")}
              onChange={(e) => patch({ asset_id: e.target.value })}
            >
              {visualAssets.map((a) => (
                <option key={a.asset_id} value={a.asset_id}>
                  [{a.category}] {a.name}
                </option>
              ))}
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Posição predefinida</label>
            <select
              className="ds-select"
              value={String(item.position ?? "center")}
              onChange={(e) => patch({ position: e.target.value, x: null, y: null })}
            >
              <option value="above_video">Acima do vídeo (3:4)</option>
              <option value="below_video">Abaixo do vídeo</option>
              <option value="center">Centro</option>
              <option value="top">Topo</option>
              <option value="bottom">Base</option>
              <option value="pip_top_right">PiP Topo Direito</option>
              <option value="pip_top_left">PiP Topo Esquerdo</option>
              <option value="pip_bottom_right">PiP Base Direita</option>
              <option value="pip_bottom_left">PiP Base Esquerda</option>
              <option value="fullscreen">Tela Cheia</option>
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Escala ({Math.round(Number(item.scale_ratio ?? 0.45) * 100)}%)</label>
            <input
              type="range"
              min={0.15}
              max={1.0}
              step={0.02}
              value={Number(item.scale_ratio ?? 0.45)}
              onChange={(e) => patch({ scale_ratio: Number(e.target.value) })}
            />
          </div>
          {typeof item.x === "number" && typeof item.y === "number" && (
            <div className="ds-field" style={{ justifyContent: "flex-end" }}>
              <Button size="sm" variant="ghost" onClick={() => patch({ x: null, y: null })}>
                Resetar posição livre ({Math.round(item.x * 100)}%, {Math.round(item.y * 100)}%)
              </Button>
            </div>
          )}
        </div>
      )}

      {/* RETRO WINDOW */}
      {selection.collection === "retro_windows" && (
        <div className="ds-form-grid">
          <div className="ds-field">
            <label className="ds-label">Título da Janela</label>
            <input
              className="ds-input"
              value={String(item.title ?? "")}
              onChange={(e) => patch({ title: e.target.value })}
            />
          </div>
          <div className="ds-field">
            <label className="ds-label">Mensagem</label>
            <input
              className="ds-input"
              value={String(item.text ?? "")}
              onChange={(e) => patch({ text: e.target.value })}
            />
          </div>
          <div className="ds-field">
            <label className="ds-label">Estilo</label>
            <select
              className="ds-select"
              value={String(item.style ?? "win95")}
              onChange={(e) => patch({ style: e.target.value })}
            >
              <option value="win95">Windows 95</option>
              <option value="macos_classic">macOS Clássico</option>
              <option value="retro_cli">Terminal Retrô</option>
            </select>
          </div>
        </div>
      )}

      {/* MOTION CUE */}
      {selection.collection === "motion_cues" && (
        <div className="ds-form-grid">
          <div className="ds-field">
            <label className="ds-label">Texto (opcional)</label>
            <input
              className="ds-input"
              value={String(item.text ?? "")}
              onChange={(e) => patch({ text: e.target.value || null })}
              placeholder="Usado em timeskips"
            />
          </div>
          <div className="ds-field">
            <label className="ds-label">Cor</label>
            <select
              className="ds-select"
              value={String(item.accent_color ?? "lime")}
              onChange={(e) => patch({ accent_color: e.target.value })}
            >
              {ACCENT_OPTIONS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Escala ({Number(item.scale ?? 1).toFixed(1)}x)</label>
            <input
              type="range"
              min={0.4}
              max={2.0}
              step={0.1}
              value={Number(item.scale ?? 1)}
              onChange={(e) => patch({ scale: Number(e.target.value) })}
            />
          </div>
        </div>
      )}

      {/* CAMERA CUE */}
      {selection.collection === "camera_cues" && (
        <div className="ds-form-grid">
          <div className="ds-field">
            <label className="ds-label">Movimento</label>
            <select
              className="ds-select"
              value={String(item.kind ?? "snap_zoom")}
              onChange={(e) => patch({ kind: e.target.value })}
            >
              <option value="snap_zoom">Snap Zoom</option>
              <option value="slow_push_in">Slow Push-In</option>
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Zoom alvo ({Number(item.target_scale ?? 1.15).toFixed(2)}x)</label>
            <input
              type="range"
              min={1.02}
              max={1.3}
              step={0.01}
              value={Number(item.target_scale ?? 1.15)}
              onChange={(e) => patch({ target_scale: Number(e.target.value) })}
            />
          </div>
        </div>
      )}

      {/* AUDIO CUE (SFX / BGM) */}
      {selection.collection === "audio_cues" && (
        <div className="ds-form-grid">
          <div className="ds-field">
            <label className="ds-label">Som ({String(item.kind).toUpperCase()})</label>
            <div className="ds-actions-row">
              <Button
                size="sm"
                variant={playingAudio ? "pink" : "primary"}
                onClick={() => togglePreviewAudio(String(item.asset_id || ""))}
              >
                {playingAudio ? <><IconStop /> Parar</> : <><IconPlay /> Ouvir</>}
              </Button>
              <select
                className="ds-select"
                style={{ flex: 1 }}
                value={String(item.asset_id ?? "")}
                onChange={(e) => patch({ asset_id: e.target.value })}
              >
                {audioAssets
                  .filter((a) => a.category === (item.kind === "bgm" ? "bgm" : "sfx"))
                  .map((a) => (
                    <option key={a.asset_id} value={a.asset_id}>
                      {a.name}
                    </option>
                  ))}
              </select>
            </div>
          </div>
          <div className="ds-field">
            <label className="ds-label">Volume ({Number(item.volume_db ?? -8)} dB)</label>
            <input
              type="range"
              min={-30}
              max={6}
              step={1}
              value={Number(item.volume_db ?? -8)}
              onChange={(e) => patch({ volume_db: Number(e.target.value) })}
            />
          </div>
        </div>
      )}

      {/* SUBTITLE OVERRIDE */}
      {selection.collection === "subtitle_overrides" && (
        <div className="ds-form-grid">
          <div className="ds-field">
            <label className="ds-label">Estilo da Legenda</label>
            <select
              className="ds-select"
              value={String(item.style ?? "reels_white")}
              onChange={(e) => patch({ style: e.target.value })}
            >
              <option value="above_video_centered">Acima do vídeo (3:4)</option>
              <option value="reels_white">Reels White</option>
              <option value="reels_yellow">Reels Yellow</option>
              <option value="minimal_bottom">Minimal Bottom</option>
              <option value="word_by_word_thin">Word by Word Thin</option>
              <option value="none">Sem legenda neste trecho</option>
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Cor de destaque</label>
            <select
              className="ds-select"
              value={String(item.accent_color ?? plan.subtitles.accent_color ?? "soft_pink")}
              onChange={(e) => patch({ accent_color: e.target.value })}
            >
              {ACCENT_OPTIONS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">Caixa das letras</label>
            <select
              className="ds-select"
              value={String(item.text_case ?? plan.subtitles.text_case ?? "default")}
              onChange={(e) => patch({ text_case: e.target.value })}
            >
              <option value="default">Padrão do estilo</option>
              <option value="uppercase">MAIÚSCULO</option>
              <option value="lowercase">minúsculo</option>
              <option value="sentence">Natural (Sentence)</option>
            </select>
          </div>
          <div className="ds-field">
            <label className="ds-label">
              Tamanho ({Math.round(Number(item.font_scale ?? plan.subtitles.font_scale ?? 1) * 100)}%)
            </label>
            <input
              type="range"
              min={0.7}
              max={1.6}
              step={0.05}
              value={Number(item.font_scale ?? plan.subtitles.font_scale ?? 1)}
              onChange={(e) => patch({ font_scale: Number(e.target.value) })}
            />
          </div>
          <div className="ds-field">
            <label className="ds-label">
              Palavras por linha ({Number(item.max_words_per_line ?? plan.subtitles.max_words_per_line ?? 4)})
            </label>
            <input
              type="range"
              min={1}
              max={12}
              step={1}
              value={Number(item.max_words_per_line ?? plan.subtitles.max_words_per_line ?? 4)}
              onChange={(e) => patch({ max_words_per_line: Number(e.target.value) })}
            />
          </div>
          <div className="ds-field" style={{ justifyContent: "flex-end", gap: "6px" }}>
            <label className="ds-actions-row" style={{ fontSize: "0.8rem", cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={
                  typeof item.highlight_active_word === "boolean"
                    ? item.highlight_active_word
                    : plan.subtitles.highlight_active_word
                }
                onChange={(e) => patch({ highlight_active_word: e.target.checked })}
              />
              Destacar palavra falada
            </label>
            <label className="ds-actions-row" style={{ fontSize: "0.8rem", cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={
                  typeof item.outline === "boolean" ? item.outline : plan.subtitles.outline
                }
                onChange={(e) => patch({ outline: e.target.checked })}
              />
              Contorno preto
            </label>
          </div>
        </div>
      )}
    </div>
  );
};

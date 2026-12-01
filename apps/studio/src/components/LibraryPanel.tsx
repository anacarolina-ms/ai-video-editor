import React, { useEffect, useMemo, useRef, useState } from "react";
import { type CatalogAssetItem, getAssetMediaUrl, studioApi } from "../api";
import { Badge, Button, IconPlay, IconPlus, IconStop } from "../design-system";

export interface LibraryDropPayload {
  kind: "asset" | "camera" | "text" | "retro" | "motion" | "framed_card" | "subtitle_override" | "media_grid";
  label: string;
  data: Record<string, unknown>;
}

export const LIBRARY_MIME_TYPE = "application/x-ai-editor-item";

const NATIVE_EFFECTS: LibraryDropPayload[] = [
  {
    kind: "framed_card",
    label: "Framed Card (Novo trecho)",
    data: {
      enabled: true,
      card_aspect: "bottom_3x4",
      background_preset: "soft_pink",
      top_headline: "Novo título do card",
      bottom_tagline: "",
      text_color: "white",
      duration: 4.0,
    },
  },
  {
    kind: "subtitle_override",
    label: "Legenda (Novo estilo no trecho)",
    data: {
      style: "reels_white",
      accent_color: "soft_pink",
      text_case: "default",
      font_scale: 1.0,
      max_words_per_line: 4,
      duration: 4.0,
    },
  },
  {
    kind: "media_grid",
    label: "Grid de Fotos/Vídeos (2×2)",
    data: {
      columns: 2,
      rows: 2,
      position: "center",
      scale_ratio: 0.84,
      gap: 12,
      border_style: "none",
      stagger_pop: true,
      duration: 3.5,
    },
  },
  {
    kind: "camera",
    label: "Snap Zoom (1.15x)",
    data: { kind: "snap_zoom", target_scale: 1.15, duration: 1.8 },
  },
  {
    kind: "camera",
    label: "Slow Push-In (1.05x)",
    data: { kind: "slow_push_in", target_scale: 1.05, duration: 4.0 },
  },
  {
    kind: "text",
    label: "Impact Word",
    data: { text: "DESTAQUE", kind: "impact_word", position: "center", accent_color: "lime", duration: 1.6 },
  },
  {
    kind: "text",
    label: "Hook Headline",
    data: { text: "Olha isso aqui", kind: "hook_headline", position: "top", accent_color: "soft_pink", duration: 2.5 },
  },
  {
    kind: "retro",
    label: "Janela Win95",
    data: { style: "win95", title: "alerta.exe", text: "Dica importante!", position: "top_right", icon: "info", accent_color: "soft_pink", duration: 3.5 },
  },
  {
    kind: "retro",
    label: "Janela macOS",
    data: { style: "macos_classic", title: "System Notice", text: "Anota isso!", position: "top_right", icon: "info", accent_color: "soft_pink", duration: 3.5 },
  },
  {
    kind: "motion",
    label: "Seta Curva Doodle",
    data: { kind: "doodle_arrow_curved", position: "top_right", accent_color: "lime", scale: 1.0, duration: 2.2 },
  },
  {
    kind: "motion",
    label: "Círculo Destaque",
    data: { kind: "doodle_circle_highlight", position: "center", accent_color: "soft_pink", scale: 1.0, duration: 2.2 },
  },
  {
    kind: "motion",
    label: "Sticker Pixel Heart",
    data: { kind: "sticker_pixel_heart", position: "top_right", accent_color: "soft_pink", scale: 1.0, duration: 2.2 },
  },
];

type LibFilter = "effects" | "overlay" | "image" | "sfx" | "bgm";

export interface LibraryPanelProps {
  busy: boolean;
  onInsertAtPlayhead: (item: LibraryDropPayload) => void;
}

const AssetThumb: React.FC<{ assetId: string; alt: string; className?: string }> = ({
  assetId,
  alt,
  className = "ds-asset-thumb",
}) => {
  const [isVideo, setIsVideo] = useState(false);
  const url = getAssetMediaUrl(assetId);
  if (isVideo) {
    return (
      <video
        src={url}
        className={className}
        muted
        playsInline
        preload="metadata"
      />
    );
  }
  return (
    <img
      src={url}
      alt={alt}
      loading="lazy"
      className={className}
      onError={() => setIsVideo(true)}
    />
  );
};

export const LibraryPanel: React.FC<LibraryPanelProps> = ({ busy, onInsertAtPlayhead }) => {
  const [filter, setFilter] = useState<LibFilter>("effects");
  const [query, setQuery] = useState("");
  const [assets, setAssets] = useState<CatalogAssetItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [playingAssetId, setPlayingAssetId] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    studioApi
      .listAssets()
      .then((res) => {
        if (active) setAssets(res.assets);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
    };
  }, []);

  const toggleAudioPreview = (assetId: string) => {
    if (playingAssetId === assetId && audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
      setPlayingAssetId(null);
      return;
    }
    if (audioRef.current) {
      audioRef.current.pause();
    }
    const audio = new Audio(getAssetMediaUrl(assetId));
    audio.onended = () => setPlayingAssetId(null);
    audio.onerror = () => setPlayingAssetId(null);
    audio.play().catch(() => setPlayingAssetId(null));
    audioRef.current = audio;
    setPlayingAssetId(assetId);
  };

  const filteredItems = useMemo<LibraryDropPayload[]>(() => {
    const q = query.trim().toLowerCase();
    if (filter === "effects") {
      return NATIVE_EFFECTS.filter((e) => !q || e.label.toLowerCase().includes(q));
    }
    return assets
      .filter((a) => a.category === filter)
      .filter((a) => !q || a.name.toLowerCase().includes(q) || a.folder_name.toLowerCase().includes(q))
      .slice(0, 60)
      .map((a) => ({
        kind: "asset",
        label: a.name,
        data: {
          asset_id: a.asset_id,
          category: a.category,
          folder_name: a.folder_name,
          duration: a.duration,
        },
      }));
  }, [assets, filter, query]);

  const handleDragStart = (e: React.DragEvent, payload: LibraryDropPayload) => {
    e.dataTransfer.setData(LIBRARY_MIME_TYPE, JSON.stringify(payload));
    e.dataTransfer.effectAllowed = "copy";
  };

  return (
    <div
      role="tabpanel"
      id="panel-library"
      aria-labelledby="tab-library"
      className="ds-field"
      style={{ gap: "10px" }}
    >
      <div className="ds-form-grid" style={{ flexShrink: 0 }}>
        <div className="ds-field">
          <label htmlFor="lib-search" className="ds-label">
            Buscar efeito ou asset
          </label>
          <input
            id="lib-search"
            type="search"
            className="ds-input"
            placeholder="Ex: kirby, switch, zoom, win95..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        <div className="ds-field">
          <label htmlFor="lib-category" className="ds-label">
            Categoria
          </label>
          <select
            id="lib-category"
            className="ds-select"
            value={filter}
            onChange={(e) => setFilter(e.target.value as LibFilter)}
          >
            <option value="effects">Efeitos Nativos (Câmera / Texto / Retrô)</option>
            <option value="overlay">Memes & Overlays (GIF/Vídeo)</option>
            <option value="image">Imagens & Memes</option>
            <option value="sfx">Efeitos Sonoros (SFX)</option>
            <option value="bgm">Trilhas Sonoras (BGM)</option>
          </select>
        </div>
      </div>

      <p className="ds-muted" style={{ flexShrink: 0 }}>
        Arraste qualquer item direto para a <strong>Timeline</strong> abaixo ou toque em{" "}
        <strong>+ Agulha</strong> para inserir no segundo atual.
      </p>

      <div className="ds-wiki-content">
        {loading && filter !== "effects" && <p className="ds-muted">Carregando catálogo...</p>}
        {!loading && filteredItems.length === 0 && (
          <p className="ds-muted">Nenhum item encontrado para essa busca.</p>
        )}
        {filteredItems.map((item, idx) => (
          <div
            key={`${item.kind}-${item.label}-${idx}`}
            className="ds-wiki-prop"
            draggable
            onDragStart={(e) => handleDragStart(e, item)}
            style={{ cursor: "grab" }}
          >
            <div className="ds-actions-row" style={{ justifyContent: "space-between" }}>
              <div className="ds-actions-row" style={{ minWidth: 0, flex: 1 }}>
                {item.kind === "asset" &&
                  (item.data.category === "image" || item.data.category === "overlay") &&
                  typeof item.data.asset_id === "string" && (
                    <AssetThumb assetId={item.data.asset_id} alt={item.label} />
                  )}
                <div style={{ minWidth: 0 }}>
                  <strong style={{ fontSize: "0.84rem", display: "block" }}>{item.label}</strong>
                  {typeof item.data.folder_name === "string" && item.data.folder_name && (
                    <span className="ds-muted" style={{ fontSize: "0.74rem" }}>
                      {item.data.folder_name}
                    </span>
                  )}
                </div>
              </div>
              <div className="ds-actions-row">
                {item.kind === "asset" &&
                  (item.data.category === "sfx" || item.data.category === "bgm") &&
                  typeof item.data.asset_id === "string" && (
                    <Button
                      size="sm"
                      variant={playingAssetId === item.data.asset_id ? "pink" : "ghost"}
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleAudioPreview(String(item.data.asset_id));
                      }}
                      title="Ouvir preview do áudio"
                      aria-label={playingAssetId === item.data.asset_id ? "Parar preview" : "Ouvir preview"}
                    >
                      {playingAssetId === item.data.asset_id ? <IconStop /> : <IconPlay />}
                    </Button>
                  )}
                <Badge tone={item.kind === "camera" ? "olive" : item.kind === "asset" ? "lime" : "pink"}>
                  {String(item.data.category || item.kind)}
                </Badge>
                <Button size="sm" variant="primary" disabled={busy} onClick={() => onInsertAtPlayhead(item)}>
                  <IconPlus size={13} /> Agulha
                </Button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

export default LibraryPanel;

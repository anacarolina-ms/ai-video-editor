import React from "react";
import type { AccentColorId, CatalogAssetItem, ColorGradePresetId, EditPlanData } from "../api";
import { Button } from "../design-system";

export interface InspectorPanelProps {
  plan: EditPlanData;
  bgmAssets: CatalogAssetItem[];
  busy: boolean;
  onChange: (nextPlan: EditPlanData) => void;
  onSave: () => void;
}

const ACCENT_SWATCHES: Array<{ id: AccentColorId; label: string; hex: string }> = [
  { id: "soft_pink", label: "Rosa Claro", hex: "#E89EB8" },
  { id: "lime", label: "Verde Limão", hex: "#89F336" },
  { id: "olive", label: "Verde Escuro", hex: "#3D4127" },
  { id: "white", label: "Branco", hex: "#FFFFFF" },
  { id: "pink", label: "Rosa LED", hex: "#FF6EC7" },
  { id: "blue", label: "Azul LED", hex: "#4CC9F0" },
  { id: "yellow", label: "Amarelo", hex: "#FFE15D" },
  { id: "orange", label: "Laranja", hex: "#FF9F43" },
  { id: "purple", label: "Roxo", hex: "#B388FF" },
];

const CARD_BACKDROP_SWATCHES: Array<{ id: string; label: string; hex: string }> = [
  { id: "soft_pink", label: "Rosa Claro", hex: "#E89EB8" },
  { id: "lime", label: "Verde Limão", hex: "#89F336" },
  { id: "olive", label: "Verde Escuro", hex: "#3D4127" },
  { id: "cream", label: "Branco / Creme", hex: "#FAF5EE" },
  { id: "charcoal", label: "Preto / Carvão", hex: "#141418" },
  { id: "hot_pink", label: "Hot Pink", hex: "#FF007F" },
  { id: "magenta", label: "Magenta", hex: "#E1007A" },
  { id: "electric_purple", label: "Roxo Elétrico", hex: "#7B2CBF" },
  { id: "cobalt_blue", label: "Azul Cobalto", hex: "#2563EB" },
  { id: "sun_orange", label: "Laranja Solar", hex: "#FF5E1A" },
  { id: "acid_yellow", label: "Amarelo Ácido", hex: "#FFE15D" },
];

const COLOR_GRADES: Array<{ id: ColorGradePresetId; label: string }> = [
  { id: "none", label: "Original (sem filtro)" },
  { id: "clean_lofi", label: "Clean Lo-Fi (suave orgânico)" },
  { id: "warm_film", label: "Warm Film (Kodak quente)" },
  { id: "cool_editorial", label: "Cool Editorial (azulado moderno)" },
  { id: "vibrant_pop", label: "Vibrant Pop (cores vivas Reels)" },
  { id: "moody_contrast", label: "Moody Contrast (cinema escuro)" },
  { id: "bw_editorial", label: "P&B Editorial (alto contraste)" },
];

export const InspectorPanel: React.FC<InspectorPanelProps> = ({
  plan,
  bgmAssets,
  busy,
  onChange,
  onSave,
}) => {
  const activeCardHex =
    plan.framed_card.background_hex ||
    CARD_BACKDROP_SWATCHES.find((s) => s.id === plan.framed_card.background_preset)?.hex ||
    "#E89EB8";

  const activeBgmCue = (plan.audio_cues || []).find((c) => c.kind === "bgm");
  const activeBgmId = typeof activeBgmCue?.asset_id === "string" ? activeBgmCue.asset_id : "";

  const handleSelectBgm = (nextBgmId: string) => {
    const nonBgm = (plan.audio_cues || []).filter((c) => c.kind !== "bgm");
    if (!nextBgmId) {
      onChange({ ...plan, audio_cues: nonBgm });
      return;
    }
    const nextBgm = {
      asset_id: nextBgmId,
      kind: "bgm",
      start: 0,
      end: null,
      volume_db: typeof activeBgmCue?.volume_db === "number" ? activeBgmCue.volume_db : -22,
      fade_in: 1.0,
      fade_out: 1.5,
    };
    onChange({ ...plan, audio_cues: [...nonBgm, nextBgm] });
  };

  return (
    <div
      role="tabpanel"
      id="panel-inspector"
      aria-labelledby="tab-inspector"
      className="ds-field"
      style={{ gap: "14px" }}
    >
      <div className="ds-form-grid">
        <div className="ds-field">
          <label htmlFor="insp-aspect" className="ds-label">
            Proporção
          </label>
          <select
            id="insp-aspect"
            className="ds-select"
            value={plan.framing.aspect_ratio}
            onChange={(e) =>
              onChange({
                ...plan,
                framing: {
                  ...plan.framing,
                  aspect_ratio: e.target.value as EditPlanData["framing"]["aspect_ratio"],
                },
              })
            }
          >
            <option value="original">Original</option>
            <option value="9:16">9:16 (Reels / Shorts)</option>
            <option value="16:9">16:9 (YouTube)</option>
          </select>
        </div>

        <div className="ds-field">
          <label htmlFor="insp-sub-style" className="ds-label">
            Estilo de legenda
          </label>
          <select
            id="insp-sub-style"
            className="ds-select"
            value={plan.subtitles.style}
            onChange={(e) =>
              onChange({
                ...plan,
                subtitles: {
                  ...plan.subtitles,
                  enabled: e.target.value !== "none",
                  style: e.target.value as EditPlanData["subtitles"]["style"],
                },
              })
            }
          >
            <option value="reels_yellow">Reels destaque</option>
            <option value="reels_white">Reels branca (sem pop)</option>
            <option value="above_video_centered">Acima do vídeo (3:4 / Card)</option>
            <option value="minimal_bottom">Minimal bottom (16:9)</option>
            <option value="word_by_word_thin">Palavra por palavra</option>
            <option value="none">Desativada</option>
          </select>
        </div>
      </div>

      {/* Swatches de cor de destaque da legenda */}
      <div className="ds-field">
        <span className="ds-label">Cor de destaque da legenda</span>
        <div className="ds-swatch-row" role="group" aria-label="Cor de destaque da legenda">
          {ACCENT_SWATCHES.map((swatch) => (
            <button
              key={swatch.id}
              type="button"
              className="ds-swatch"
              style={{ backgroundColor: swatch.hex }}
              title={`${swatch.label} (${swatch.hex})`}
              aria-label={`Legenda: ${swatch.label}`}
              aria-pressed={plan.subtitles.accent_color === swatch.id}
              onClick={() =>
                onChange({
                  ...plan,
                  subtitles: { ...plan.subtitles, accent_color: swatch.id },
                })
              }
            />
          ))}
        </div>
      </div>

      {/* Color Grade & BGM */}
      <div className="ds-form-grid">
        <div className="ds-field">
          <label htmlFor="insp-color" className="ds-label">
            Color grade
          </label>
          <select
            id="insp-color"
            className="ds-select"
            value={plan.color_grade.preset}
            onChange={(e) =>
              onChange({
                ...plan,
                color_grade: {
                  ...plan.color_grade,
                  preset: e.target.value as ColorGradePresetId,
                },
              })
            }
          >
            {COLOR_GRADES.map((cg) => (
              <option key={cg.id} value={cg.id}>
                {cg.label}
              </option>
            ))}
          </select>
        </div>

        <div className="ds-field">
          <label htmlFor="insp-bgm" className="ds-label">
            Trilha sonora (BGM)
          </label>
          <select
            id="insp-bgm"
            className="ds-select"
            value={activeBgmId}
            onChange={(e) => handleSelectBgm(e.target.value)}
          >
            <option value="">Sem trilha sonora</option>
            {bgmAssets.map((asset) => (
              <option key={asset.asset_id} value={asset.asset_id}>
                {asset.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Toggles principais */}
      <div className="ds-form-grid">
        <label className="ds-toggle-row">
          <span>EQ voz quente</span>
          <input
            type="checkbox"
            checked={plan.audio_polish.warm_voice_eq}
            onChange={(e) =>
              onChange({
                ...plan,
                audio_polish: { ...plan.audio_polish, warm_voice_eq: e.target.checked },
              })
            }
          />
        </label>

        <label className="ds-toggle-row">
          <span>Compressor + Loudnorm</span>
          <input
            type="checkbox"
            checked={plan.audio_polish.smooth_compressor}
            onChange={(e) =>
              onChange({
                ...plan,
                audio_polish: { ...plan.audio_polish, smooth_compressor: e.target.checked },
              })
            }
          />
        </label>

        <label className="ds-toggle-row">
          <span>Card colorido (Framed)</span>
          <input
            type="checkbox"
            checked={plan.framed_card.enabled}
            onChange={(e) =>
              onChange({
                ...plan,
                framed_card: { ...plan.framed_card, enabled: e.target.checked },
              })
            }
          />
        </label>

        <label className="ds-toggle-row">
          <span>Grão 35mm</span>
          <input
            type="checkbox"
            checked={plan.color_grade.film_grain_35mm}
            onChange={(e) =>
              onChange({
                ...plan,
                color_grade: { ...plan.color_grade, film_grain_35mm: e.target.checked },
              })
            }
          />
        </label>

        <label className="ds-toggle-row">
          <span>Assinatura / Watermark + SFX</span>
          <input
            type="checkbox"
            checked={Boolean(plan.intro_card?.show_watermark)}
            onChange={(e) =>
              onChange({
                ...plan,
                intro_card: { ...plan.intro_card, show_watermark: e.target.checked },
              })
            }
          />
        </label>
      </div>

      {/* Opções detalhadas do Card Colorido */}
      {plan.framed_card.enabled && (
        <div className="ds-subpanel" aria-label="Configurações do Card Colorido">
          <div className="ds-field">
            <span className="ds-label">Cor do Card Colorido ({activeCardHex})</span>
            <div className="ds-swatch-row" role="group" aria-label="Cor de fundo do card colorido">
              {CARD_BACKDROP_SWATCHES.map((swatch) => {
                const isSelected =
                  !plan.framed_card.background_hex &&
                  plan.framed_card.background_preset === swatch.id;
                return (
                  <button
                    key={swatch.id}
                    type="button"
                    className="ds-swatch"
                    style={{ backgroundColor: swatch.hex }}
                    title={`${swatch.label} (${swatch.hex})`}
                    aria-label={`Card: ${swatch.label}`}
                    aria-pressed={isSelected}
                    onClick={() =>
                      onChange({
                        ...plan,
                        framed_card: {
                          ...plan.framed_card,
                          background_preset: swatch.id,
                          background_hex: null,
                        },
                      })
                    }
                  />
                );
              })}

              <label htmlFor="card-custom-hex" className="sr-only">
                Cor personalizada hexadecimal do card
              </label>
              <input
                id="card-custom-hex"
                type="color"
                className="ds-color-input"
                value={activeCardHex}
                title="Escolher cor personalizada"
                onChange={(e) =>
                  onChange({
                    ...plan,
                    framed_card: {
                      ...plan.framed_card,
                      background_hex: e.target.value.toUpperCase(),
                    },
                  })
                }
              />
            </div>
          </div>

          <div className="ds-form-grid">
            <div className="ds-field">
              <label htmlFor="card-aspect" className="ds-label">
                Formato do card
              </label>
              <select
                id="card-aspect"
                className="ds-select"
                value={plan.framed_card.card_aspect}
                onChange={(e) => {
                  const nextAspect = e.target.value;
                  const defaultRatio =
                    nextAspect === "widescreen_16x9"
                      ? 1.0
                      : nextAspect === "bottom_3x4"
                        ? 0.9
                        : 0.78;
                  onChange({
                    ...plan,
                    framed_card: {
                      ...plan.framed_card,
                      card_aspect: nextAspect,
                      card_width_ratio: defaultRatio,
                    },
                  });
                }}
              >
                <option value="portrait_card">Card flutuante (4 lados)</option>
                <option value="widescreen_16x9">Faixa 16:9 centralizada</option>
                <option value="bottom_3x4">3:4 encostado na base</option>
              </select>
            </div>

            <div className="ds-field">
              <label htmlFor="card-text-color" className="ds-label">
                Cor do texto do card
              </label>
              <select
                id="card-text-color"
                className="ds-select"
                value={plan.framed_card.text_color}
                onChange={(e) =>
                  onChange({
                    ...plan,
                    framed_card: {
                      ...plan.framed_card,
                      text_color: e.target.value as "white" | "black",
                    },
                  })
                }
              >
                <option value="white">Branco</option>
                <option value="black">Preto</option>
              </select>
            </div>
          </div>
        </div>
      )}

      <Button variant="primary" disabled={busy} onClick={onSave}>
        Salvar e atualizar preview
      </Button>
    </div>
  );
};

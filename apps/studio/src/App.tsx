import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { PlayerRef } from "@remotion/player";
import type { MainVideoProps } from "@remotion-src/types";
import {
  CatalogAssetItem,
  EditPlanData,
  ExporterSpecItem,
  ProjectDetail,
  ProjectSummary,
  StageSpecItem,
  studioApi,
} from "./api";
import { InspectorPanel } from "./components/InspectorPanel";
import type { LibraryDropPayload } from "./components/LibraryPanel";
import { PlayerStage } from "./components/PlayerStage";
import { StagesPanel } from "./components/StagesPanel";
import { StudioHeader } from "./components/StudioHeader";
import { Timeline } from "./components/Timeline";
import { TranscriptPanel } from "./components/TranscriptPanel";
import { Card } from "./design-system";
import { buildSegmentsFromKeptWords, computeKeptWordIndices } from "./transcriptUtils";

const LazyJsonPanel = lazy(() => import("./components/JsonPanel"));
const LazyWikiPanel = lazy(() => import("./components/WikiPanel"));
const LazyLibraryPanel = lazy(() => import("./components/LibraryPanel"));

type TabId = "transcript" | "stages" | "inspector" | "library" | "json" | "wiki";

const TABS: Array<{ id: TabId; label: string }> = [
  { id: "transcript", label: "Transcrição" },
  { id: "stages", label: "Etapas IA" },
  { id: "inspector", label: "Inspetor" },
  { id: "library", label: "Biblioteca" },
  { id: "json", label: "JSON" },
  { id: "wiki", label: "Wiki" },
];

export const App: React.FC = () => {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [stages, setStages] = useState<StageSpecItem[]>([]);
  const [exporters, setExporters] = useState<ExporterSpecItem[]>([]);
  const [catalogAssets, setCatalogAssets] = useState<CatalogAssetItem[]>([]);
  const [selectedVisualIndex, setSelectedVisualIndex] = useState<number | null>(null);
  const [previewDirty, setPreviewDirty] = useState(false);
  const [selectedId, setSelectedId] = useState<string>("");
  const [detail, setDetail] = useState<ProjectDetail | null>(null);
  const [plan, setPlan] = useState<EditPlanData | null>(null);
  const [remotionProps, setRemotionProps] = useState<MainVideoProps | null>(null);
  const [keptWords, setKeptWords] = useState<Set<number>>(new Set());
  const [activeTab, setActiveTab] = useState<TabId>("transcript");
  const [stagePrompt, setStagePrompt] = useState("");
  const [jsonDraft, setJsonDraft] = useState("");
  const [busyMsg, setBusyMsg] = useState<string>("");
  const [notice, setNotice] = useState<{ text: string; isError?: boolean } | null>(null);
  const [currentTimeSec, setCurrentTimeSec] = useState<number>(0);
  const playerRef = useRef<PlayerRef | null>(null);

  const loadProject = useCallback(async (projectId: string) => {
    setBusyMsg("Carregando projeto...");
    try {
      const data = await studioApi.getProject(projectId);
      setDetail(data);
      setPlan(data.plan);
      setJsonDraft(JSON.stringify(data.plan, null, 2));
      setKeptWords(computeKeptWordIndices(data.words, data.plan.segments));
      if (data.remotion_props && "sourceVideoUrl" in data.remotion_props) {
        setRemotionProps(data.remotion_props as MainVideoProps);
      } else {
        setRemotionProps(null);
      }
      setNotice(null);
    } catch (err) {
      setNotice({ text: String(err), isError: true });
    } finally {
      setBusyMsg("");
    }
  }, []);

  useEffect(() => {
    const boot = async () => {
      try {
        const [meta, list, allAssetsRes] = await Promise.all([
          studioApi.getMeta(),
          studioApi.listProjects(),
          studioApi.listAssets(),
        ]);
        setStages(meta.stages);
        setExporters(meta.exporters);
        setProjects(list.projects);
        setCatalogAssets(allAssetsRes.assets);

        const params = new URLSearchParams(window.location.search);
        const fromUrl = params.get("project");
        const initialId = fromUrl || list.projects[0]?.project_id || "";
        if (initialId) {
          setSelectedId(initialId);
          await loadProject(initialId);
        }
      } catch (err) {
        setNotice({ text: String(err), isError: true });
      }
    };
    void boot();
  }, [loadProject]);

  const bgmAssets = useMemo(
    () => catalogAssets.filter((a) => a.category === "bgm"),
    [catalogAssets]
  );

  const hesitationSet = useMemo(
    () => new Set(detail?.hesitation_indices ?? []),
    [detail?.hesitation_indices]
  );

  const savePlanUpdate = async (nextPlan: EditPlanData, instruction: string, stage = "manual") => {
    if (!detail) return;
    setBusyMsg("Salvando versão do EditPlan...");
    try {
      const res = await studioApi.savePlan(detail.project_id, nextPlan, instruction, stage);
      setPlan(res.plan);
      setJsonDraft(JSON.stringify(res.plan, null, 2));
      setKeptWords(computeKeptWordIndices(detail.words, res.plan.segments));
      setDetail((prev) => (prev ? { ...prev, plan: res.plan, versions: res.versions } : prev));
      setRemotionProps(res.remotion_props);
      setNotice({ text: `Plano salvo (v${res.version}).` });
    } catch (err) {
      setNotice({ text: String(err), isError: true });
    } finally {
      setBusyMsg("");
    }
  };

  const handleToggleWord = (idx: number) => {
    setKeptWords((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
  };

  const handleCutHesitations = () => {
    setKeptWords((prev) => {
      const next = new Set(prev);
      hesitationSet.forEach((idx) => next.delete(idx));
      return next;
    });
  };

  const handleUpsertReplacement = (wrong: string, correct: string) => {
    setPlan((prev) => {
      if (!prev) return prev;
      const existing = prev.subtitle_replacements ?? [];
      const filtered = existing.filter((r) => r.wrong.trim().toLowerCase() !== wrong.trim().toLowerCase());
      const next = [...filtered, { wrong: wrong.trim(), correct: correct.trim() }];
      const updated = { ...prev, subtitle_replacements: next };
      setJsonDraft(JSON.stringify(updated, null, 2));
      return updated;
    });
  };

  const handleRemoveReplacement = (wrong: string) => {
    setPlan((prev) => {
      if (!prev) return prev;
      const existing = prev.subtitle_replacements ?? [];
      const next = existing.filter((r) => r.wrong.trim().toLowerCase() !== wrong.trim().toLowerCase());
      const updated = { ...prev, subtitle_replacements: next };
      setJsonDraft(JSON.stringify(updated, null, 2));
      return updated;
    });
  };

  const handleApplyTranscriptCuts = async () => {
    if (!detail || !plan) return;
    const segments = buildSegmentsFromKeptWords(detail.words, keptWords, detail.metadata.duration);
    const repCount = plan.subtitle_replacements?.length ?? 0;
    await savePlanUpdate(
      {
        ...plan,
        segments,
        summary_pt: `Transcrição atualizada (${segments.length} trechos${repCount ? `, ${repCount} correções` : ""})`,
      },
      "Cortes e correções ajustados pela transcrição no Web Studio",
      "rough_cut"
    );
  };

  const handleRunStage = async (stageId: string) => {
    if (!detail) return;
    setBusyMsg(`Executando IA (${stageId})...`);
    try {
      // Sincroniza ajustes locais ainda não salvos antes de rodar a etapa para nunca sobrescrever refinos manuais
      if (plan && JSON.stringify(plan) !== JSON.stringify(detail.plan)) {
        await studioApi.savePlan(
          detail.project_id,
          plan,
          "Auto-save antes de executar etapa IA",
          "manual"
        );
      }
      const res = await studioApi.runStage(detail.project_id, stageId, stagePrompt);
      setPlan(res.plan);
      setJsonDraft(JSON.stringify(res.plan, null, 2));
      setKeptWords(computeKeptWordIndices(detail.words, res.plan.segments));
      setDetail((prev) => (prev ? { ...prev, plan: res.plan, versions: res.versions } : prev));
      setRemotionProps(res.remotion_props);
      setNotice({ text: `Etapa '${stageId}' aplicada (v${res.version}): ${res.plan.summary_pt}` });
    } catch (err) {
      setNotice({ text: String(err), isError: true });
    } finally {
      setBusyMsg("");
    }
  };

  const handleUndo = async () => {
    if (!detail) return;
    setBusyMsg("Restaurando versão anterior...");
    try {
      const res = await studioApi.undoPlan(detail.project_id);
      setPlan(res.plan);
      setJsonDraft(JSON.stringify(res.plan, null, 2));
      setKeptWords(computeKeptWordIndices(detail.words, res.plan.segments));
      setDetail((prev) => (prev ? { ...prev, plan: res.plan, versions: res.versions } : prev));
      setRemotionProps(res.remotion_props);
      setNotice({ text: `Versão v${res.version} restaurada.` });
    } catch (err) {
      setNotice({ text: String(err), isError: true });
    } finally {
      setBusyMsg("");
    }
  };

  const handleBuildProxy = async () => {
    if (!detail) return;
    setBusyMsg("Gerando proxy 540p via FFmpeg...");
    try {
      const res = await studioApi.buildProxy(detail.project_id);
      setDetail((prev) => (prev ? { ...prev, proxy_ready: true } : prev));
      setRemotionProps(res.remotion_props);
      setNotice({ text: "Proxy 540p pronto para edição fluida no PC, tablet e celular." });
    } catch (err) {
      setNotice({ text: String(err), isError: true });
    } finally {
      setBusyMsg("");
    }
  };

  const handleExport = async (target: "clean_bundle" | "capcut_local" | "capcut_cloud") => {
    if (!detail) return;
    setBusyMsg(`Exportando (${target})...`);
    try {
      const res = await studioApi.exportProject(detail.project_id, target);
      const warnBlock = res.warnings.length ? `\n\nAvisos:\n- ${res.warnings.join("\n- ")}` : "";
      setNotice({ text: `${res.instructions_pt}${warnBlock}` });
    } catch (err) {
      setNotice({ text: String(err), isError: true });
    } finally {
      setBusyMsg("");
    }
  };

  const handleSendTelegram = async () => {
    if (!detail) return;
    setBusyMsg("Renderizando prévia 720p e enviando para o Telegram...");
    try {
      if (plan && JSON.stringify(plan) !== JSON.stringify(detail.plan)) {
        await studioApi.savePlan(
          detail.project_id,
          plan,
          "Auto-save antes de enviar prévia ao Telegram",
          "manual"
        );
      }
      const res = await studioApi.sendPreviewToTelegram(detail.project_id, true);
      setNotice({
        text: `Prévia 720p (${res.size_mb} MB) enviada para o seu Telegram!`,
      });
    } catch (err) {
      setNotice({ text: String(err), isError: true });
    } finally {
      setBusyMsg("");
    }
  };

  const handleDropFiles = async (files: FileList, dropTimeSec: number) => {
    if (!detail || !plan || files.length === 0) return;
    setBusyMsg(`Importando ${files.length} arquivo(s) para a timeline...`);
    try {
      let nextPlan: EditPlanData = {
        ...plan,
        visual_cues: [...plan.visual_cues],
        audio_cues: [...plan.audio_cues],
      };
      const totalDur =
        remotionProps?.durationInFrames && remotionProps?.fps
          ? remotionProps.durationInFrames / remotionProps.fps
          : detail.metadata.duration;
      let backedUp = false;
      let addedBgm = false;

      for (const file of Array.from(files)) {
        const res = await studioApi.uploadAsset(file, true);
        if (res.drive_backup_queued) backedUp = true;
        const asset = res.asset;
        const start = Number(Math.max(0, Math.min(totalDur - 0.3, dropTimeSec)).toFixed(3));

        if (asset.category === "sfx" || asset.category === "bgm") {
          const isBgm = asset.category === "bgm";
          if (isBgm) addedBgm = true;
          nextPlan.audio_cues.push({
            asset_id: asset.asset_id,
            kind: isBgm ? "bgm" : "sfx",
            start: isBgm ? 0 : start,
            end: null,
            volume_db: isBgm ? -22 : -7,
            fade_in: isBgm ? 1.0 : 0,
            fade_out: isBgm ? 1.5 : 0,
          });
        } else {
          const dur = asset.duration && asset.duration > 0.3 ? Math.min(asset.duration, 5.0) : 3.0;
          const end = Number(Math.min(totalDur, start + dur).toFixed(3));
          nextPlan.visual_cues.push({
            asset_id: asset.asset_id,
            kind: asset.category === "image" ? "image" : "overlay",
            start,
            end,
            position: nextPlan.framed_card.enabled ? "above_video" : "center",
            scale_ratio: 0.55,
            opacity: 1.0,
            chroma_key: null,
            border_style: "none",
            animate_pop: true,
            anchor_text: null,
          });
        }
      }

      if (addedBgm || files.length > 0) {
        const allRes = await studioApi.listAssets();
        setCatalogAssets(allRes.assets);
      }

      await savePlanUpdate(
        nextPlan,
        `Mídia importada na timeline em ${dropTimeSec.toFixed(1)}s`,
        "manual"
      );
      setNotice({
        text: backedUp
          ? `Mídia adicionada em ${dropTimeSec.toFixed(1)}s! Backup no Google Drive (Studio_Uploads) iniciado em segundo plano.`
          : `Mídia adicionada localmente em ${dropTimeSec.toFixed(1)}s!`,
      });
    } catch (err) {
      setNotice({ text: String(err), isError: true });
    } finally {
      setBusyMsg("");
    }
  };

  const handleInsertLibraryItem = async (item: LibraryDropPayload, dropTimeSec: number) => {
    if (!detail || !plan) return;
    const totalDur =
      remotionProps?.durationInFrames && remotionProps?.fps
        ? remotionProps.durationInFrames / remotionProps.fps
        : detail.metadata.duration;
    const start = Number(Math.max(0, Math.min(totalDur - 0.3, dropTimeSec)).toFixed(3));
    const dur = typeof item.data.duration === "number" && item.data.duration > 0.2 ? item.data.duration : 2.5;
    const end = Number(Math.min(totalDur, start + dur).toFixed(3));

    const nextPlan: EditPlanData = {
      ...plan,
      visual_cues: [...plan.visual_cues],
      media_grids: [...(plan.media_grids || [])],
      framed_card_overrides: [...(plan.framed_card_overrides || [])],
      audio_cues: [...plan.audio_cues],
      camera_cues: [...plan.camera_cues],
      text_overlays: [...plan.text_overlays],
      retro_windows: [...plan.retro_windows],
      motion_cues: [...plan.motion_cues],
    };

    if (item.kind === "framed_card") {
      nextPlan.framed_card_overrides = [
        ...(nextPlan.framed_card_overrides || []),
        {
          start,
          end,
          enabled: item.data.enabled !== false,
          card_aspect: item.data.card_aspect || plan.framed_card.card_aspect || "bottom_3x4",
          background_preset: item.data.background_preset || plan.framed_card.background_preset || "soft_pink",
          top_headline: item.data.top_headline || "Novo título do card",
          bottom_tagline: item.data.bottom_tagline || null,
          text_color: item.data.text_color || plan.framed_card.text_color || "white",
        },
      ];
    } else if (item.kind === "subtitle_override") {
      nextPlan.subtitle_overrides = [
        ...(nextPlan.subtitle_overrides || []),
        {
          start,
          end,
          style: item.data.style || "reels_white",
          accent_color: item.data.accent_color || plan.subtitles.accent_color || "soft_pink",
          text_case: item.data.text_case || "default",
          outline: plan.subtitles.outline,
          highlight_active_word: plan.subtitles.highlight_active_word,
          max_words_per_line: item.data.max_words_per_line ?? plan.subtitles.max_words_per_line ?? 4,
          font_scale: item.data.font_scale ?? plan.subtitles.font_scale ?? 1.0,
        },
      ];
    } else if (item.kind === "media_grid") {
      const sampleVisuals = catalogAssets
        .filter((a) => a.category === "image" || a.category === "overlay")
        .slice(0, 4)
        .map((a) => a.asset_id);
      if (sampleVisuals.length === 0) {
        setNotice({
          text: "Adicione pelo menos 1 imagem/GIF ao catálogo antes de criar um Grid.",
          isError: true,
        });
        return;
      }
      nextPlan.media_grids.push({
        asset_ids: sampleVisuals,
        columns: item.data.columns ?? 2,
        rows: item.data.rows ?? 2,
        start,
        end,
        position: item.data.position || "center",
        scale_ratio: item.data.scale_ratio ?? 0.84,
        gap: item.data.gap ?? 12,
        border_style: item.data.border_style || "none",
        stagger_pop: item.data.stagger_pop !== false,
        anchor_text: null,
      });
    } else if (item.kind === "camera") {
      nextPlan.camera_cues.push({
        kind: item.data.kind,
        start,
        end,
        target_scale: item.data.target_scale ?? 1.15,
        anchor_text: null,
      });
    } else if (item.kind === "text") {
      nextPlan.text_overlays.push({
        text: item.data.text || "DESTAQUE",
        kind: item.data.kind || "impact_word",
        start,
        end,
        position: item.data.position || "center",
        accent_color: item.data.accent_color || "lime",
        outline: false,
        font_name: null,
        anchor_text: null,
      });
    } else if (item.kind === "retro") {
      nextPlan.retro_windows.push({
        style: item.data.style || "win95",
        title: item.data.title || "dica.exe",
        text: item.data.text || "Dica!",
        start,
        end,
        position: item.data.position || "top_right",
        icon: item.data.icon || "info",
        accent_color: item.data.accent_color || "soft_pink",
        scale: 1.0,
        anchor_text: null,
      });
    } else if (item.kind === "motion") {
      nextPlan.motion_cues.push({
        kind: item.data.kind || "doodle_arrow_curved",
        start,
        end,
        position: item.data.position || "top_right",
        accent_color: item.data.accent_color || "lime",
        scale: item.data.scale ?? 1.0,
        text: null,
      });
    } else if (item.kind === "asset") {
      const cat = String(item.data.category || "overlay");
      if (cat === "sfx" || cat === "bgm") {
        const isBgm = cat === "bgm";
        nextPlan.audio_cues.push({
          asset_id: item.data.asset_id,
          kind: isBgm ? "bgm" : "sfx",
          start: isBgm ? 0 : start,
          end: null,
          volume_db: isBgm ? -22 : -7,
          fade_in: isBgm ? 1.0 : 0,
          fade_out: isBgm ? 1.5 : 0,
        });
      } else {
        nextPlan.visual_cues.push({
          asset_id: item.data.asset_id,
          kind: cat === "image" ? "image" : "overlay",
          start,
          end,
          position: nextPlan.framed_card.enabled ? "above_video" : "center",
          scale_ratio: 0.55,
          opacity: 1.0,
          chroma_key: null,
          border_style: "none",
          animate_pop: true,
          anchor_text: null,
        });
      }
    }

    await savePlanUpdate(nextPlan, `Inserido '${item.label}' na timeline (${start.toFixed(1)}s)`, "manual");
  };

  const handleTransformVisualCue = useCallback(
    (index: number, patch: { x: number; y: number; scale_ratio: number }) => {
      setPlan((prev) => {
        if (!prev) return prev;
        const nextVisuals = prev.visual_cues.map((cue, idx) =>
          idx === index ? { ...cue, ...patch } : cue
        );
        const nextPlan: EditPlanData = { ...prev, visual_cues: nextVisuals };
        setJsonDraft(JSON.stringify(nextPlan, null, 2));
        return nextPlan;
      });
      setRemotionProps((prev) => {
        if (!prev) return prev;
        const nextPropsVisuals = prev.visualCues.map((cue, idx) =>
          idx === index
            ? { ...cue, x: patch.x, y: patch.y, scale: patch.scale_ratio }
            : cue
        );
        return { ...prev, visualCues: nextPropsVisuals };
      });
      setPreviewDirty(true);
    },
    []
  );

  const handleRender4k = async () => {
    if (!detail) return;
    setBusyMsg("Renderizando final em 4K...");
    try {
      const res = await studioApi.renderProject(detail.project_id, "final_4k");
      setNotice({ text: `Render 4K concluído (${res.engine_used}): ${res.output_path}` });
    } catch (err) {
      setNotice({ text: String(err), isError: true });
    } finally {
      setBusyMsg("");
    }
  };

  return (
    <div className="ds-shell">
      <a href="#studio-main" className="skip-link">
        Ir para o editor
      </a>

      <StudioHeader
        projects={projects}
        selectedId={selectedId}
        detail={detail}
        exporters={exporters}
        busy={!!busyMsg}
        onSelectProject={(id) => {
          setSelectedId(id);
          void loadProject(id);
        }}
        onBuildProxy={() => void handleBuildProxy()}
        onUndo={() => void handleUndo()}
        onExport={(target) => void handleExport(target)}
        onSendTelegram={() => void handleSendTelegram()}
        onRender4k={() => void handleRender4k()}
      />

      <div className="ds-banner-wrap" aria-live="polite" aria-atomic="true">
        {busyMsg && <div className="ds-banner">{busyMsg}</div>}
        {!busyMsg && notice && (
          <div className={`ds-banner ${notice.isError ? "ds-banner--error" : ""}`}>{notice.text}</div>
        )}
      </div>

      <main id="studio-main" className="ds-main">
        <PlayerStage
          remotionProps={remotionProps}
          fallbackDurationSec={detail?.metadata.duration || 1}
          renderKey={`${detail?.project_id || "none"}-v${detail?.versions.length || 0}-${remotionProps?.durationInFrames || 0}-${remotionProps?.sourceVideoUrl || ""}`}
          summaryPt={plan?.summary_pt}
          playerRef={playerRef}
          onTimeChange={setCurrentTimeSec}
          visualCues={plan?.visual_cues}
          currentTimeSec={currentTimeSec}
          selectedVisualIndex={selectedVisualIndex}
          onTransformVisualCue={handleTransformVisualCue}
        />

        <Card as="aside" ariaLabel="Ferramentas de edição">
          <div className="ds-tablist" role="tablist" aria-label="Painéis de edição">
            {TABS.map((tab) => (
              <button
                key={tab.id}
                id={`tab-${tab.id}`}
                type="button"
                role="tab"
                className="ds-tab"
                aria-selected={activeTab === tab.id}
                aria-controls={`panel-${tab.id}`}
                onClick={() => setActiveTab(tab.id)}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {activeTab === "transcript" && detail && (
            <TranscriptPanel
              words={detail.words}
              keptWords={keptWords}
              hesitationSet={hesitationSet}
              replacements={plan?.subtitle_replacements ?? []}
              busy={!!busyMsg}
              onToggleWord={handleToggleWord}
              onCutHesitations={handleCutHesitations}
              onUpsertReplacement={handleUpsertReplacement}
              onRemoveReplacement={handleRemoveReplacement}
              onApplyCuts={() => void handleApplyTranscriptCuts()}
            />
          )}

          {activeTab === "stages" && (
            <StagesPanel
              stages={stages}
              instruction={stagePrompt}
              busy={!!busyMsg}
              hasProject={!!detail}
              onInstructionChange={setStagePrompt}
              onRunStage={(id) => void handleRunStage(id)}
            />
          )}

          {activeTab === "inspector" && plan && (
            <InspectorPanel
              plan={plan}
              bgmAssets={bgmAssets}
              busy={!!busyMsg}
              onChange={setPlan}
              onSave={() => void savePlanUpdate(plan, "Ajuste no Inspetor do Web Studio")}
            />
          )}

          {activeTab === "library" && (
            <Suspense fallback={<p className="ds-muted">Carregando biblioteca de edição...</p>}>
              <LazyLibraryPanel
                busy={!!busyMsg}
                onInsertAtPlayhead={(item) => void handleInsertLibraryItem(item, currentTimeSec)}
              />
            </Suspense>
          )}

          {activeTab === "json" && (
            <Suspense fallback={<p className="ds-muted">Carregando editor JSON...</p>}>
              <LazyJsonPanel
                value={jsonDraft}
                busy={!!busyMsg}
                onChange={setJsonDraft}
                onApply={() => {
                  try {
                    const parsed = JSON.parse(jsonDraft) as EditPlanData;
                    void savePlanUpdate(parsed, "Edição direta de JSON no Web Studio");
                  } catch (err) {
                    setNotice({ text: `JSON inválido: ${String(err)}`, isError: true });
                  }
                }}
              />
            </Suspense>
          )}

          {activeTab === "wiki" && (
            <Suspense fallback={<p className="ds-muted">Carregando biblioteca do EditPlan...</p>}>
              <LazyWikiPanel />
            </Suspense>
          )}
        </Card>
      </main>

      {plan && detail && (
        <Timeline
          plan={plan}
          currentTimeSec={currentTimeSec}
          totalDurationSec={
            remotionProps?.durationInFrames && remotionProps?.fps
              ? remotionProps.durationInFrames / remotionProps.fps
              : detail.metadata.duration
          }
          busy={!!busyMsg}
          externalDirty={previewDirty}
          catalogAssets={catalogAssets}
          onSelectVisualCue={setSelectedVisualIndex}
          onCatalogUpdated={() => {
            studioApi.listAssets().then((res) => setCatalogAssets(res.assets)).catch(() => {});
          }}
          onSeek={(sec) => {
            setCurrentTimeSec(sec);
            const fps = remotionProps?.fps || detail.metadata.fps || 30;
            playerRef.current?.seekTo(Math.max(0, Math.round(sec * fps)));
          }}
          onChangePlan={(nextPlan) => {
            setPlan(nextPlan);
            setJsonDraft(JSON.stringify(nextPlan, null, 2));
          }}
          onSaveTimeline={(nextPlan, label) => {
            setPreviewDirty(false);
            void savePlanUpdate(nextPlan, label, "manual");
          }}
          onDropFiles={(files, dropSec) => void handleDropFiles(files, dropSec)}
          onDropLibraryItem={(item, dropSec) => void handleInsertLibraryItem(item, dropSec)}
        />
      )}
    </div>
  );
};

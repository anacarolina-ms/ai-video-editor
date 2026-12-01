import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CatalogAssetItem, EditPlanData } from "../api";
import {
  Badge,
  Button,
  IconCaptions,
  IconClipboard,
  IconCopy,
  IconFrame,
  IconMinus,
  IconPlus,
  IconRedo,
  IconScissors,
  IconTrash,
  IconUndo,
  IconUpload,
} from "../design-system";
import { LIBRARY_MIME_TYPE, type LibraryDropPayload } from "./libraryTypes";
import { type InspectorSelection, TimelineInspector } from "./TimelineInspector";

type TrackKind = "video" | "visual" | "text" | "camera" | "sfx" | "bgm";
type CueCollection =
  | "visual_cues"
  | "media_grids"
  | "retro_windows"
  | "motion_cues"
  | "text_overlays"
  | "framed_card_overrides"
  | "subtitle_overrides"
  | "camera_cues"
  | "audio_cues";

interface SelectedItem {
  track: TrackKind;
  index: number;
  collection: "segments" | CueCollection;
}

interface CopiedCue {
  collection: CueCollection;
  item: Record<string, unknown>;
  durationSec: number;
}

interface TimelineClipItem {
  key: string;
  collection?: CueCollection;
  index?: number;
  start: number;
  end: number;
  label: string;
  title: string;
  variant: "visual" | "text" | "camera" | "audio" | "bgm";
  readonly?: boolean;
}

interface PackedClipItem extends TimelineClipItem {
  lane: number;
  leftPx: number;
  widthPx: number;
}

const LANE_STEP_PX = 32;
const TRACK_PAD_Y = 5;
const CLIP_HEIGHT_PX = 28;

function packLanes(items: TimelineClipItem[], pxPerSec: number): {
  packed: PackedClipItem[];
  laneCount: number;
  trackHeight: number;
} {
  const prepared = items
    .map((item) => {
      const safeStart = Math.max(0, item.start);
      const safeEnd = Math.max(safeStart + 0.15, item.end);
      const leftPx = safeStart * pxPerSec;
      const widthPx = Math.max(28, (safeEnd - safeStart) * pxPerSec);
      return { ...item, leftPx, widthPx, rightPx: leftPx + widthPx + 3 };
    })
    .sort((a, b) => a.leftPx - b.leftPx || b.widthPx - a.widthPx);

  const laneEnds: number[] = [];
  const packed: PackedClipItem[] = [];

  for (const item of prepared) {
    let assignedLane = laneEnds.findIndex((endPx) => endPx <= item.leftPx);
    if (assignedLane === -1) {
      assignedLane = laneEnds.length;
      laneEnds.push(item.rightPx);
    } else {
      laneEnds[assignedLane] = item.rightPx;
    }
    packed.push({
      key: item.key,
      collection: item.collection,
      index: item.index,
      start: item.start,
      end: item.end,
      label: item.label,
      title: item.title,
      variant: item.variant,
      readonly: item.readonly,
      lane: assignedLane,
      leftPx: item.leftPx,
      widthPx: item.widthPx,
    });
  }

  const laneCount = Math.max(1, laneEnds.length);
  const trackHeight = laneCount * LANE_STEP_PX + TRACK_PAD_Y * 2;
  return { packed, laneCount, trackHeight };
}

export interface TimelineProps {
  plan: EditPlanData;
  currentTimeSec: number;
  totalDurationSec: number;
  busy: boolean;
  externalDirty?: boolean;
  catalogAssets?: CatalogAssetItem[];
  onSeek: (timeSec: number) => void;
  onChangePlan: (nextPlan: EditPlanData) => void;
  onSaveTimeline: (nextPlan: EditPlanData, label: string) => void;
  onDropFiles?: (files: FileList, dropTimeSec: number) => void;
  onDropLibraryItem?: (item: LibraryDropPayload, dropTimeSec: number) => void;
  onSelectVisualCue?: (index: number | null) => void;
  onCatalogUpdated?: () => void;
}

function formatTimecode(sec: number): string {
  const safe = Math.max(0, sec);
  const mins = Math.floor(safe / 60);
  const secs = Math.floor(safe % 60);
  const hundredths = Math.floor((safe - Math.floor(safe)) * 100);
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}.${String(hundredths).padStart(2, "0")}`;
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName.toLowerCase();
  return tag === "input" || tag === "textarea" || tag === "select" || target.isContentEditable;
}

export const Timeline: React.FC<TimelineProps> = ({
  plan,
  currentTimeSec,
  totalDurationSec,
  busy,
  externalDirty = false,
  catalogAssets = [],
  onSeek,
  onChangePlan,
  onSaveTimeline,
  onDropFiles,
  onDropLibraryItem,
  onSelectVisualCue,
  onCatalogUpdated,
}) => {
  const [pxPerSec, setPxPerSec] = useState(32);
  const [selected, setSelected] = useState<SelectedItem | null>(null);
  const [globalCardSelected, setGlobalCardSelected] = useState(false);
  const [globalSubtitlesSelected, setGlobalSubtitlesSelected] = useState(false);
  const [copiedCue, setCopiedCue] = useState<CopiedCue | null>(null);
  const [undoStack, setUndoStack] = useState<EditPlanData[]>([]);
  const [redoStack, setRedoStack] = useState<EditPlanData[]>([]);
  const [isDragOver, setIsDragOver] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [shortcutHint, setShortcutHint] = useState("");
  const [guideLineSec, setGuideLineSec] = useState<number | null>(null);
  const canvasRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const hintTimerRef = useRef<number | null>(null);
  const lastCoalescedUndoRef = useRef<number>(0);

  useEffect(() => {
    return () => {
      if (hintTimerRef.current !== null) {
        window.clearTimeout(hintTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (!onSelectVisualCue) return;
    if (selected && selected.collection === "visual_cues") {
      onSelectVisualCue(selected.index);
    } else {
      onSelectVisualCue(null);
    }
  }, [selected, onSelectVisualCue]);

  const safeDuration = Math.max(1, totalDurationSec);
  const canvasWidth = Math.max(640, Math.ceil(safeDuration * pxPerSec) + 40);

  const flashHint = useCallback((msg: string) => {
    setShortcutHint(msg);
    if (hintTimerRef.current !== null) {
      window.clearTimeout(hintTimerRef.current);
    }
    hintTimerRef.current = window.setTimeout(() => {
      setShortcutHint("");
      hintTimerRef.current = null;
    }, 1800);
  }, []);

  const pushUndoSnapshot = useCallback((snapshot: EditPlanData, coalesce = false) => {
    const now = Date.now();
    if (coalesce && now - lastCoalescedUndoRef.current < 800) {
      return;
    }
    if (coalesce) {
      lastCoalescedUndoRef.current = now;
    } else {
      lastCoalescedUndoRef.current = 0;
    }
    setUndoStack((prev) => [...prev.slice(-29), snapshot]);
    setRedoStack([]);
  }, []);

  const handleLocalUndo = useCallback(() => {
    if (undoStack.length === 0) return;
    const prevPlan = undoStack[undoStack.length - 1];
    setUndoStack((prev) => prev.slice(0, -1));
    setRedoStack((prev) => [...prev.slice(-29), plan]);
    onChangePlan(prevPlan);
    setDirty(true);
    flashHint("Ctrl+Z aplicado");
  }, [undoStack, plan, onChangePlan, flashHint]);

  const handleLocalRedo = useCallback(() => {
    if (redoStack.length === 0) return;
    const nextPlan = redoStack[redoStack.length - 1];
    setRedoStack((prev) => prev.slice(0, -1));
    setUndoStack((prev) => [...prev.slice(-29), plan]);
    onChangePlan(nextPlan);
    setDirty(true);
    flashHint("Ctrl+Y aplicado");
  }, [redoStack, plan, onChangePlan, flashHint]);

  const handleCopySelected = useCallback(() => {
    if (!selected || selected.collection === "segments") return;
    const list = (plan[selected.collection] as Array<Record<string, unknown>>) || [];
    const item = list[selected.index];
    if (!item) return;
    const start = Number(item.start ?? 0);
    const end = typeof item.end === "number" ? item.end : start + 1.5;
    setCopiedCue({
      collection: selected.collection,
      item: { ...item },
      durationSec: Math.max(0.2, end - start),
    });
    flashHint("Copiado (Ctrl+C)");
  }, [selected, plan, flashHint]);

  const handlePasteAtPlayhead = useCallback(() => {
    if (!copiedCue) return;
    pushUndoSnapshot(plan);
    const list = (plan[copiedCue.collection] as Array<Record<string, unknown>>) || [];
    const newStart = Number(Math.max(0, Math.min(safeDuration - 0.2, currentTimeSec)).toFixed(3));
    const hasEnd = typeof copiedCue.item.end === "number";
    const pasted: Record<string, unknown> = {
      ...copiedCue.item,
      start: newStart,
      ...(hasEnd ? { end: Number(Math.min(safeDuration, newStart + copiedCue.durationSec).toFixed(3)) } : {}),
      ...("anchor_text" in copiedCue.item ? { anchor_text: null } : {}),
    };
    const nextList = [...list, pasted];
    const nextPlan: EditPlanData = { ...plan, [copiedCue.collection]: nextList };
    onChangePlan(nextPlan);
    setDirty(true);
    flashHint(`Colado em ${formatTimecode(newStart)} (Ctrl+V)`);
  }, [copiedCue, plan, safeDuration, currentTimeSec, pushUndoSnapshot, onChangePlan, flashHint]);

  const handleDeleteSelected = useCallback(() => {
    if (!selected) return;
    pushUndoSnapshot(plan);
    if (selected.collection === "segments") {
      if (plan.segments.length <= 1) return;
      const nextSegments = plan.segments.filter((_, i) => i !== selected.index);
      const nextPlan: EditPlanData = { ...plan, segments: nextSegments };
      onChangePlan(nextPlan);
      setSelected(null);
      setDirty(true);
      return;
    }

    const list = (plan[selected.collection] as Array<Record<string, unknown>>) || [];
    const nextList = list.filter((_, i) => i !== selected.index);
    const nextPlan: EditPlanData = { ...plan, [selected.collection]: nextList };
    onChangePlan(nextPlan);
    setSelected(null);
    setDirty(true);
  }, [selected, plan, pushUndoSnapshot, onChangePlan]);

  // Atalhos de teclado da timeline: Ctrl+Z, Ctrl+Y, Ctrl+C, Ctrl+V, Delete
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (isEditableElement(e.target)) return;
      const mod = e.ctrlKey || e.metaKey;
      const key = e.key.toLowerCase();

      if (mod && key === "z" && !e.shiftKey) {
        if (undoStack.length > 0) {
          e.preventDefault();
          handleLocalUndo();
        }
      } else if (mod && (key === "y" || (key === "z" && e.shiftKey))) {
        if (redoStack.length > 0) {
          e.preventDefault();
          handleLocalRedo();
        }
      } else if (mod && key === "c" && selected && selected.collection !== "segments") {
        e.preventDefault();
        handleCopySelected();
      } else if (mod && key === "v" && copiedCue) {
        e.preventDefault();
        handlePasteAtPlayhead();
      } else if ((e.key === "Delete" || e.key === "Backspace") && selected) {
        e.preventDefault();
        handleDeleteSelected();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    undoStack.length,
    redoStack.length,
    selected,
    copiedCue,
    handleLocalUndo,
    handleLocalRedo,
    handleCopySelected,
    handlePasteAtPlayhead,
    handleDeleteSelected,
  ]);

  // Calcula timelineStart acumulado para cada segmento de vídeo
  const videoBlocks = useMemo(() => {
    let cursor = 0;
    return plan.segments.map((seg, idx) => {
      const dur = Math.max(0.1, seg.end - seg.start);
      const block = { index: idx, tlStart: cursor, tlEnd: cursor + dur, dur, seg };
      cursor += dur;
      return block;
    });
  }, [plan.segments]);

  const ticks = useMemo(() => {
    const step = pxPerSec >= 60 ? 1 : pxPerSec >= 28 ? 2 : 5;
    const arr: number[] = [];
    for (let t = 0; t <= safeDuration; t += step) {
      arr.push(t);
    }
    return arr;
  }, [safeDuration, pxPerSec]);

  const clientXToSec = (clientX: number): number => {
    const el = canvasRef.current;
    if (!el) return 0;
    const rect = el.getBoundingClientRect();
    const x = Math.max(0, clientX - rect.left);
    return Number(Math.min(safeDuration, x / pxPerSec).toFixed(3));
  };

  const handleRulerPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    onSeek(clientXToSec(e.clientX));
    const onMove = (ev: PointerEvent) => onSeek(clientXToSec(ev.clientX));
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const startCueDrag = (
    e: React.PointerEvent,
    collection: CueCollection,
    index: number,
    mode: "move" | "resize-left" | "resize-right"
  ) => {
    e.stopPropagation();
    const list = (plan[collection] as Array<Record<string, unknown>>) || [];
    const item = list[index];
    if (!item) return;

    const origStart = Number(item.start ?? 0);
    const origEnd =
      typeof item.end === "number"
        ? item.end
        : Math.min(safeDuration, origStart + (item.kind === "bgm" ? safeDuration : 1.5));
    const origDur = Math.max(0.2, origEnd - origStart);
    const startClientX = e.clientX;
    let pushedUndo = false;

    const track: TrackKind =
      collection === "camera_cues"
        ? "camera"
        : collection === "audio_cues"
          ? item.kind === "bgm"
            ? "bgm"
            : "sfx"
          : collection === "text_overlays" ||
              collection === "framed_card_overrides" ||
              collection === "subtitle_overrides"
            ? "text"
            : "visual";
    setSelected({ track, index, collection });

    // Coleta pontos de alinhamento (agulha, cortes de vídeo e bordas de outros clipes)
    const snapTargets: number[] = [0, currentTimeSec, safeDuration];
    videoBlocks.forEach((b) => {
      snapTargets.push(b.tlStart, b.tlEnd);
    });
    const allCueCollections: CueCollection[] = [
      "visual_cues",
      "media_grids",
      "retro_windows",
      "motion_cues",
      "text_overlays",
      "framed_card_overrides",
      "subtitle_overrides",
      "camera_cues",
      "audio_cues",
    ];
    for (const col of allCueCollections) {
      const entries = (plan[col] as Array<Record<string, unknown>>) || [];
      entries.forEach((entry, idx) => {
        if (col === collection && idx === index) return;
        const s = Number(entry.start ?? 0);
        snapTargets.push(s);
        if (typeof entry.end === "number") snapTargets.push(entry.end);
      });
    }

    const snapThresholdSec = 7 / pxPerSec;
    const findSnap = (val: number): number | null => {
      let best: number | null = null;
      let bestDist = snapThresholdSec;
      for (const target of snapTargets) {
        const dist = Math.abs(target - val);
        if (dist <= bestDist) {
          bestDist = dist;
          best = target;
        }
      }
      return best;
    };

    const onMove = (ev: PointerEvent) => {
      const deltaSec = (ev.clientX - startClientX) / pxPerSec;
      if (Math.abs(deltaSec) < 0.02) return;
      if (!pushedUndo) {
        pushUndoSnapshot(plan);
        pushedUndo = true;
      }

      let nextStart = origStart;
      let nextEnd = origEnd;
      let matchedGuide: number | null = null;

      if (mode === "move") {
        nextStart = Math.max(0, Math.min(safeDuration - 0.2, origStart + deltaSec));
        nextEnd = Math.min(safeDuration, nextStart + origDur);
        const snapStart = findSnap(nextStart);
        const snapEnd = findSnap(nextEnd);
        if (snapStart !== null) {
          nextStart = Math.max(0, Math.min(safeDuration - 0.2, snapStart));
          nextEnd = Math.min(safeDuration, nextStart + origDur);
          matchedGuide = snapStart;
        } else if (snapEnd !== null && snapEnd - origDur >= 0) {
          nextEnd = Math.min(safeDuration, snapEnd);
          nextStart = Math.max(0, nextEnd - origDur);
          matchedGuide = snapEnd;
        }
      } else if (mode === "resize-left") {
        nextStart = Math.max(0, Math.min(origEnd - 0.2, origStart + deltaSec));
        const snapStart = findSnap(nextStart);
        if (snapStart !== null && snapStart <= origEnd - 0.2) {
          nextStart = Math.max(0, snapStart);
          matchedGuide = snapStart;
        }
      } else {
        nextEnd = Math.min(safeDuration, Math.max(origStart + 0.2, origEnd + deltaSec));
        const snapEnd = findSnap(nextEnd);
        if (snapEnd !== null && snapEnd >= origStart + 0.2) {
          nextEnd = Math.min(safeDuration, snapEnd);
          matchedGuide = snapEnd;
        }
      }

      setGuideLineSec(matchedGuide);

      const nextList = list.map((entry, i) =>
        i === index
          ? {
              ...entry,
              start: Number(nextStart.toFixed(3)),
              ...(entry.end !== null || mode !== "move"
                ? { end: Number(nextEnd.toFixed(3)) }
                : {}),
              ...("anchor_text" in entry && entry.anchor_text != null ? { anchor_text: null } : {}),
            }
          : entry
      );
      onChangePlan({ ...plan, [collection]: nextList });
      setDirty(true);
    };

    const onUp = () => {
      setGuideLineSec(null);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const handleSplitAtPlayhead = () => {
    const hit = videoBlocks.find(
      (b) => currentTimeSec > b.tlStart + 0.2 && currentTimeSec < b.tlEnd - 0.2
    );
    if (!hit) return;

    pushUndoSnapshot(plan);
    const offsetInSeg = currentTimeSec - hit.tlStart;
    const splitSrc = Number((hit.seg.start + offsetInSeg).toFixed(3));
    const left = { ...hit.seg, end: splitSrc, reason: hit.seg.reason || "Corte na timeline" };
    const right = { ...hit.seg, start: splitSrc, reason: hit.seg.reason || "Corte na timeline" };

    const nextSegments = [
      ...plan.segments.slice(0, hit.index),
      left,
      right,
      ...plan.segments.slice(hit.index + 1),
    ];
    const nextPlan: EditPlanData = {
      ...plan,
      segments: nextSegments,
      summary_pt: `Corte dividido em ${formatTimecode(currentTimeSec)} (${nextSegments.length} trechos)`,
    };
    onChangePlan(nextPlan);
    setDirty(true);
    flashHint(`Cortado em ${formatTimecode(currentTimeSec)}`);
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragOver(true);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragOver(false);
    const dropSec = clientXToSec(e.clientX);

    const libRaw = e.dataTransfer.getData(LIBRARY_MIME_TYPE);
    if (libRaw && onDropLibraryItem) {
      try {
        const parsed = JSON.parse(libRaw) as LibraryDropPayload;
        pushUndoSnapshot(plan);
        onDropLibraryItem(parsed, dropSec);
        return;
      } catch {
        // Fallback para arquivos
      }
    }

    if (onDropFiles && e.dataTransfer.files?.length) {
      pushUndoSnapshot(plan);
      onDropFiles(e.dataTransfer.files, dropSec);
    }
  };

  // Faixa Visual & Grids (visual_cues, media_grids, retro_windows, motion_cues)
  const visualTrack = useMemo(() => {
    const items: TimelineClipItem[] = [];
    (plan.visual_cues || []).forEach((c, idx) => {
      const start = Number(c.start ?? 0);
      const end = Number(c.end ?? start + 2);
      const label = String(c.anchor_text || c.asset_id || "Visual");
      items.push({
        key: `visual_cues-${idx}`,
        collection: "visual_cues",
        index: idx,
        start,
        end,
        label,
        title: `Visual: ${label} (${start.toFixed(2)}s – ${end.toFixed(2)}s)`,
        variant: "visual",
      });
    });
    (plan.media_grids || []).forEach((g, idx) => {
      const start = Number(g.start ?? 0);
      const end = Number(g.end ?? start + 3);
      const count = Array.isArray(g.asset_ids) ? g.asset_ids.length : 0;
      const cols = Number(g.columns ?? 2);
      const rows = Number(g.rows ?? 2);
      const label = `Grid ${cols}×${rows}${count ? ` (${count})` : ""}`;
      items.push({
        key: `media_grids-${idx}`,
        collection: "media_grids",
        index: idx,
        start,
        end,
        label,
        title: `${label} (${start.toFixed(2)}s – ${end.toFixed(2)}s)`,
        variant: "visual",
      });
    });
    (plan.retro_windows || []).forEach((c, idx) => {
      const start = Number(c.start ?? 0);
      const end = Number(c.end ?? start + 3);
      const label = `Retrô: ${String(c.title || c.style || "")}`;
      items.push({
        key: `retro_windows-${idx}`,
        collection: "retro_windows",
        index: idx,
        start,
        end,
        label,
        title: `${label} (${start.toFixed(2)}s – ${end.toFixed(2)}s)`,
        variant: "visual",
      });
    });
    (plan.motion_cues || []).forEach((c, idx) => {
      const start = Number(c.start ?? 0);
      const end = Number(c.end ?? start + 2);
      const label = String(c.text ? `${c.kind}: ${c.text}` : c.kind || "Motion");
      items.push({
        key: `motion_cues-${idx}`,
        collection: "motion_cues",
        index: idx,
        start,
        end,
        label,
        title: `Motion: ${label} (${start.toFixed(2)}s – ${end.toFixed(2)}s)`,
        variant: "visual",
      });
    });
    return packLanes(items, pxPerSec);
  }, [plan.visual_cues, plan.media_grids, plan.retro_windows, plan.motion_cues, pxPerSec]);

  // Faixa Texto & Card (text_overlays, framed_card_overrides, subtitle_overrides + indicadores globais)
  const textCardTrack = useMemo(() => {
    const items: TimelineClipItem[] = [];

    if (plan.intro_card?.enabled && plan.intro_card.text?.trim()) {
      const dur = Math.max(0.5, Number(plan.intro_card.duration ?? 2));
      items.push({
        key: "global-intro-card",
        start: 0,
        end: Math.min(safeDuration, dur),
        label: `Intro: ${plan.intro_card.text.trim()}`,
        title: `Intro Card (${dur.toFixed(1)}s) — edite na aba Config`,
        variant: "text",
        readonly: true,
      });
    }

    if (plan.framed_card?.enabled) {
      const txt = [plan.framed_card.top_headline, plan.framed_card.bottom_tagline]
        .filter((s) => Boolean(s?.trim()))
        .join(" • ");
      items.push({
        key: "global-framed-card",
        start: 0,
        end: safeDuration,
        label: txt ? `Card base: ${txt}` : `Card base (${plan.framed_card.card_aspect || "3:4"})`,
        title: `Framed Card Base (${plan.framed_card.background_preset}) — clique para editar`,
        variant: "text",
        readonly: true,
      });
    }

    if (plan.subtitles?.enabled) {
      items.push({
        key: "global-subtitles",
        start: 0,
        end: safeDuration,
        label: `Legenda base (${plan.subtitles.style})`,
        title: `Estilo global de legenda (${plan.subtitles.style}, ${plan.subtitles.accent_color}) — clique para editar`,
        variant: "text",
        readonly: true,
      });
    }

    (plan.framed_card_overrides || []).forEach((fco, idx) => {
      const start = Number(fco.start ?? 0);
      const end = Number(fco.end ?? start + 3);
      const headline = String(fco.top_headline || fco.bottom_tagline || "");
      const aspect = fco.card_aspect ? String(fco.card_aspect) : "";
      const label = headline
        ? `Card: ${headline}`
        : fco.enabled === false
          ? "Card: OFF"
          : `Card${aspect ? ` (${aspect})` : ""}`;
      items.push({
        key: `framed_card_overrides-${idx}`,
        collection: "framed_card_overrides",
        index: idx,
        start,
        end,
        label,
        title: `Framed Card Override: ${label} (${start.toFixed(2)}s – ${end.toFixed(2)}s)`,
        variant: "text",
      });
    });

    (plan.text_overlays || []).forEach((c, idx) => {
      const start = Number(c.start ?? 0);
      const end = Number(c.end ?? start + 2);
      const label = `Texto: ${String(c.text || "")}`;
      items.push({
        key: `text_overlays-${idx}`,
        collection: "text_overlays",
        index: idx,
        start,
        end,
        label,
        title: `${label} (${start.toFixed(2)}s – ${end.toFixed(2)}s)`,
        variant: "text",
      });
    });

    (plan.subtitle_overrides || []).forEach((ov, idx) => {
      const start = Number(ov.start ?? 0);
      const end = Number(ov.end ?? start + 2);
      const label = `Legenda: ${String(ov.style || "override")}`;
      items.push({
        key: `subtitle_overrides-${idx}`,
        collection: "subtitle_overrides",
        index: idx,
        start,
        end,
        label,
        title: `${label} (${start.toFixed(2)}s – ${end.toFixed(2)}s)`,
        variant: "text",
      });
    });

    return packLanes(items, pxPerSec);
  }, [
    plan.intro_card,
    plan.framed_card,
    plan.subtitles,
    plan.framed_card_overrides,
    plan.text_overlays,
    plan.subtitle_overrides,
    safeDuration,
    pxPerSec,
  ]);

  // Faixa Câmera
  const cameraTrack = useMemo(() => {
    const items: TimelineClipItem[] = (plan.camera_cues || []).map((cue, idx) => {
      const start = Number(cue.start ?? 0);
      const end = Number(cue.end ?? start + 1.5);
      const label = String(cue.kind || "zoom");
      return {
        key: `camera_cues-${idx}`,
        collection: "camera_cues",
        index: idx,
        start,
        end,
        label,
        title: `Câmera: ${label} (${start.toFixed(2)}s – ${end.toFixed(2)}s)`,
        variant: "camera",
      };
    });
    return packLanes(items, pxPerSec);
  }, [plan.camera_cues, pxPerSec]);

  // Faixas Áudio separadas: SFX e BGM (evita BGM esconder SFX + empilha SFX próximos)
  const { sfxTrack, bgmTrack } = useMemo(() => {
    const sfxItems: TimelineClipItem[] = [];
    const bgmItems: TimelineClipItem[] = [];
    (plan.audio_cues || []).forEach((cue, idx) => {
      const isBgm = cue.kind === "bgm";
      const start = Number(cue.start ?? 0);
      const end =
        typeof cue.end === "number"
          ? cue.end
          : isBgm
            ? safeDuration
            : Math.min(safeDuration, start + 1.4);
      const assetLabel = String(cue.asset_id || "");
      const item: TimelineClipItem = {
        key: `audio_cues-${idx}`,
        collection: "audio_cues",
        index: idx,
        start,
        end,
        label: isBgm ? `BGM • ${assetLabel}` : `SFX • ${assetLabel}`,
        title: `${isBgm ? "BGM" : "SFX"}: ${assetLabel} (${start.toFixed(2)}s${typeof cue.end === "number" ? ` – ${cue.end.toFixed(2)}s` : ""})`,
        variant: isBgm ? "bgm" : "audio",
      };
      if (isBgm) bgmItems.push(item);
      else sfxItems.push(item);
    });
    return {
      sfxTrack: packLanes(sfxItems, pxPerSec),
      bgmTrack: packLanes(bgmItems, pxPerSec),
    };
  }, [plan.audio_cues, safeDuration, pxPerSec]);

  const handleUpdateCue = useCallback(
    (
      collection: CueCollection,
      index: number,
      patch: Record<string, unknown>
    ) => {
      pushUndoSnapshot(plan, true);
      const list = (plan[collection] as Array<Record<string, unknown>>) || [];
      const nextList = list.map((entry, i) => (i === index ? { ...entry, ...patch } : entry));
      onChangePlan({ ...plan, [collection]: nextList });
      setDirty(true);
    },
    [plan, pushUndoSnapshot, onChangePlan]
  );

  const handleUpdateGlobalFramedCard = useCallback(
    (patch: Partial<EditPlanData["framed_card"]>) => {
      pushUndoSnapshot(plan, true);
      onChangePlan({
        ...plan,
        framed_card: { ...plan.framed_card, ...patch },
      });
      setDirty(true);
    },
    [plan, pushUndoSnapshot, onChangePlan]
  );

  const handleAddFramedCardOverride = useCallback(() => {
    pushUndoSnapshot(plan);
    const start = Number(Math.max(0, Math.min(safeDuration - 0.5, currentTimeSec)).toFixed(3));
    const end = Number(Math.min(safeDuration, start + 4.0).toFixed(3));
    const currentList = plan.framed_card_overrides || [];
    const newOverride = {
      start,
      end,
      enabled: true,
      card_aspect: plan.framed_card.card_aspect || "bottom_3x4",
      background_preset: plan.framed_card.background_preset || "soft_pink",
      top_headline: "Novo texto do card",
      bottom_tagline: null,
      text_color: plan.framed_card.text_color || "white",
    };
    const nextList = [...currentList, newOverride];
    onChangePlan({ ...plan, framed_card_overrides: nextList });
    setGlobalCardSelected(false);
    setGlobalSubtitlesSelected(false);
    setSelected({ track: "text", collection: "framed_card_overrides", index: nextList.length - 1 });
    setDirty(true);
    flashHint(`Novo Card em ${formatTimecode(start)}`);
  }, [plan, safeDuration, currentTimeSec, pushUndoSnapshot, onChangePlan, flashHint]);

  const handleUpdateGlobalSubtitles = useCallback(
    (patch: Partial<EditPlanData["subtitles"]>) => {
      pushUndoSnapshot(plan, true);
      onChangePlan({
        ...plan,
        subtitles: { ...plan.subtitles, ...patch },
      });
      setDirty(true);
    },
    [plan, pushUndoSnapshot, onChangePlan]
  );

  const handleAddSubtitleOverride = useCallback(() => {
    pushUndoSnapshot(plan);
    const start = Number(Math.max(0, Math.min(safeDuration - 0.5, currentTimeSec)).toFixed(3));
    const end = Number(Math.min(safeDuration, start + 4.0).toFixed(3));
    const currentList = plan.subtitle_overrides || [];
    const newOverride = {
      start,
      end,
      style: plan.subtitles.style === "reels_white" ? "reels_yellow" : "reels_white",
      accent_color: plan.subtitles.accent_color || "soft_pink",
      text_case: plan.subtitles.text_case || "default",
      outline: plan.subtitles.outline,
      highlight_active_word: plan.subtitles.highlight_active_word,
      max_words_per_line: plan.subtitles.max_words_per_line || 4,
      font_scale: plan.subtitles.font_scale || 1.0,
    };
    const nextList = [...currentList, newOverride];
    onChangePlan({ ...plan, subtitle_overrides: nextList });
    setGlobalCardSelected(false);
    setGlobalSubtitlesSelected(false);
    setSelected({ track: "text", collection: "subtitle_overrides", index: nextList.length - 1 });
    setDirty(true);
    flashHint(`Nova Legenda em ${formatTimecode(start)}`);
  }, [plan, safeDuration, currentTimeSec, pushUndoSnapshot, onChangePlan, flashHint]);

  const inspectorSelection: InspectorSelection | null = useMemo(() => {
    if (globalCardSelected) return { kind: "global_framed_card" };
    if (globalSubtitlesSelected) return { kind: "global_subtitles" };
    if (selected && selected.collection !== "segments") {
      return { kind: "cue", collection: selected.collection, index: selected.index };
    }
    return null;
  }, [globalCardSelected, globalSubtitlesSelected, selected]);

  const renderPackedTrack = (track: { packed: PackedClipItem[]; trackHeight: number }) => (
    <div className="ds-timeline-track" style={{ height: `${track.trackHeight}px` }}>
      {track.packed.map((item) => {
        const isGlobalCard = item.key === "global-framed-card";
        const isGlobalSub = item.key === "global-subtitles";
        const isSel = isGlobalCard
          ? globalCardSelected
          : isGlobalSub
            ? globalSubtitlesSelected
            : !item.readonly &&
              item.collection !== undefined &&
              item.index !== undefined &&
              selected?.collection === item.collection &&
              selected.index === item.index;
        return (
          <div
            key={item.key}
            className={`ds-tl-clip ds-tl-clip--${item.variant} ${item.readonly ? "ds-tl-clip--readonly" : ""} ${isSel ? "ds-tl-clip--selected" : ""}`.trim()}
            style={{
              left: `${item.leftPx}px`,
              width: `${item.widthPx}px`,
              top: `${TRACK_PAD_Y + item.lane * LANE_STEP_PX}px`,
              height: `${CLIP_HEIGHT_PX}px`,
            }}
            onPointerDown={(e) => {
              if (isGlobalCard) {
                setSelected(null);
                setGlobalSubtitlesSelected(false);
                setGlobalCardSelected(true);
                return;
              }
              if (isGlobalSub) {
                setSelected(null);
                setGlobalCardSelected(false);
                setGlobalSubtitlesSelected(true);
                return;
              }
              if (item.readonly || !item.collection || item.index === undefined) {
                onSeek(item.start);
                return;
              }
              setGlobalCardSelected(false);
              setGlobalSubtitlesSelected(false);
              startCueDrag(e, item.collection, item.index, "move");
            }}
            title={item.title}
          >
            {!item.readonly && item.collection && item.index !== undefined && (
              <span
                className="ds-tl-handle ds-tl-handle--left"
                onPointerDown={(e) => startCueDrag(e, item.collection!, item.index!, "resize-left")}
              />
            )}
            {item.label}
            {!item.readonly && item.collection && item.index !== undefined && (
              <span
                className="ds-tl-handle ds-tl-handle--right"
                onPointerDown={(e) => startCueDrag(e, item.collection!, item.index!, "resize-right")}
              />
            )}
          </div>
        );
      })}
    </div>
  );

  const playheadLeft = Math.min(canvasWidth - 2, Math.max(0, currentTimeSec * pxPerSec));

  return (
    <section className="ds-timeline-wrap" aria-label="Timeline multi-faixas">
      <div
        className={`ds-timeline-card ${isDragOver ? "ds-timeline-card--drop" : ""}`.trim()}
        onDragOver={handleDragOver}
        onDragLeave={() => setIsDragOver(false)}
        onDrop={handleDrop}
      >
        <div className="ds-timeline-toolbar">
          <div className="ds-actions-row">
            <span className="ds-timeline-timecode">
              {formatTimecode(currentTimeSec)} / {formatTimecode(safeDuration)}
            </span>
            <Button size="sm" variant="ghost" disabled={undoStack.length === 0} onClick={handleLocalUndo} title="Desfazer (Ctrl+Z)" aria-label="Desfazer">
              <IconUndo />
            </Button>
            <Button size="sm" variant="ghost" disabled={redoStack.length === 0} onClick={handleLocalRedo} title="Refazer (Ctrl+Y)" aria-label="Refazer">
              <IconRedo />
            </Button>
            <Button size="sm" disabled={busy} onClick={handleSplitAtPlayhead} title="Divide o vídeo na posição da agulha">
              <IconScissors /> Cortar
            </Button>
            <Button size="sm" disabled={busy} onClick={handleAddFramedCardOverride} title="Adiciona novo trecho de Framed Card na agulha">
              <IconFrame /> Card
            </Button>
            <Button size="sm" disabled={busy} onClick={handleAddSubtitleOverride} title="Adiciona novo trecho de estilo de legenda na agulha">
              <IconCaptions /> Legenda
            </Button>
            <Button
              size="sm"
              disabled={!selected || selected.collection === "segments"}
              onClick={handleCopySelected}
              title="Copiar efeito selecionado (Ctrl+C)"
            >
              <IconCopy /> Copiar
            </Button>
            <Button
              size="sm"
              disabled={!copiedCue}
              onClick={handlePasteAtPlayhead}
              title="Colar efeito na agulha (Ctrl+V)"
            >
              <IconClipboard /> Colar
            </Button>
            <Button
              size="sm"
              variant="pink"
              disabled={busy || !selected}
              onClick={handleDeleteSelected}
              title="Remover bloco selecionado (Delete)"
            >
              <IconTrash /> Remover
            </Button>
            {onDropFiles && (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".png,.jpg,.jpeg,.webp,.gif,.mp4,.mov,.webm,.wav,.mp3,.m4a,.ogg"
                  className="sr-only"
                  onChange={(e) => {
                    if (e.target.files?.length) {
                      onDropFiles(e.target.files, currentTimeSec);
                      e.target.value = "";
                    }
                  }}
                />
                <Button size="sm" disabled={busy} onClick={() => fileInputRef.current?.click()}>
                  <IconUpload /> Importar mídia
                </Button>
              </>
            )}
          </div>

          <div className="ds-actions-row">
            {shortcutHint && <Badge tone="lime">{shortcutHint}</Badge>}
            {isDragOver && <Badge tone="lime">Solte na timeline!</Badge>}
            <Button size="sm" variant="ghost" onClick={() => setPxPerSec((z) => Math.max(12, z - 8))} aria-label="Diminuir zoom da timeline">
              <IconMinus />
            </Button>
            <Badge tone="neutral">{pxPerSec}px/s</Badge>
            <Button size="sm" variant="ghost" onClick={() => setPxPerSec((z) => Math.min(120, z + 8))} aria-label="Aumentar zoom da timeline">
              <IconPlus />
            </Button>
            {(dirty || externalDirty) && (
              <Button
                size="sm"
                variant="primary"
                disabled={busy}
                onClick={() => {
                  setDirty(false);
                  onSaveTimeline(plan, "Ajustes na timeline e preview");
                }}
              >
                Salvar timeline
              </Button>
            )}
          </div>
        </div>

        <div className="ds-timeline-body">
          <div className="ds-timeline-labels" aria-hidden="true">
            <div className="ds-timeline-label-cell ds-timeline-label-cell--ruler">Tempo</div>
            <div className="ds-timeline-label-cell">Vídeo ({plan.segments.length})</div>
            <div className="ds-timeline-label-cell" style={{ height: `${visualTrack.trackHeight}px` }}>
              Visual ({visualTrack.packed.length})
            </div>
            <div className="ds-timeline-label-cell" style={{ height: `${textCardTrack.trackHeight}px` }}>
              Texto/Card ({textCardTrack.packed.length})
            </div>
            <div className="ds-timeline-label-cell" style={{ height: `${cameraTrack.trackHeight}px` }}>
              Câmera ({cameraTrack.packed.length})
            </div>
            <div className="ds-timeline-label-cell" style={{ height: `${sfxTrack.trackHeight}px` }}>
              SFX ({sfxTrack.packed.length})
            </div>
            <div className="ds-timeline-label-cell" style={{ height: `${bgmTrack.trackHeight}px` }}>
              BGM ({bgmTrack.packed.length})
            </div>
          </div>

          <div className="ds-timeline-scroll">
            <div ref={canvasRef} className="ds-timeline-canvas" style={{ width: `${canvasWidth}px` }}>
              <div className="ds-timeline-playhead" style={{ left: `${playheadLeft}px` }} />
              {guideLineSec !== null && (
                <div className="ds-timeline-guide" style={{ left: `${guideLineSec * pxPerSec}px` }}>
                  <span className="ds-timeline-guide-tag">{formatTimecode(guideLineSec)}</span>
                </div>
              )}

              <div
                className="ds-timeline-ruler"
                role="slider"
                aria-label="Agulha da timeline"
                aria-valuemin={0}
                aria-valuemax={Math.round(safeDuration)}
                aria-valuenow={Math.round(currentTimeSec)}
                tabIndex={0}
                onPointerDown={handleRulerPointerDown}
              >
                {ticks.map((t) => (
                  <span key={t} className="ds-timeline-tick" style={{ left: `${t * pxPerSec}px` }}>
                    {t}s
                  </span>
                ))}
              </div>

              <div className="ds-timeline-track">
                {videoBlocks.map((b) => {
                  const isSel = selected?.collection === "segments" && selected.index === b.index;
                  return (
                    <div
                      key={`v-${b.index}`}
                      className={`ds-tl-clip ds-tl-clip--video ${isSel ? "ds-tl-clip--selected" : ""}`}
                      style={{
                        left: `${b.tlStart * pxPerSec}px`,
                        width: `${Math.max(18, b.dur * pxPerSec - 2)}px`,
                      }}
                      onClick={() => {
                        setSelected({ track: "video", index: b.index, collection: "segments" });
                        onSeek(b.tlStart);
                      }}
                      title={`Clipe ${b.index + 1}: ${b.seg.start.toFixed(2)}s → ${b.seg.end.toFixed(2)}s`}
                    >
                      #{b.index + 1} ({b.dur.toFixed(1)}s)
                    </div>
                  );
                })}
              </div>

              {renderPackedTrack(visualTrack)}
              {renderPackedTrack(textCardTrack)}
              {renderPackedTrack(cameraTrack)}
              {renderPackedTrack(sfxTrack)}
              {renderPackedTrack(bgmTrack)}
            </div>
          </div>
        </div>

        {inspectorSelection && (
          <TimelineInspector
            plan={plan}
            selection={inspectorSelection}
            catalogAssets={catalogAssets}
            onUpdateCue={handleUpdateCue}
            onUpdateGlobalFramedCard={handleUpdateGlobalFramedCard}
            onAddFramedCardOverride={handleAddFramedCardOverride}
            onUpdateGlobalSubtitles={handleUpdateGlobalSubtitles}
            onAddSubtitleOverride={handleAddSubtitleOverride}
            onCatalogUpdated={onCatalogUpdated}
            onClose={() => {
              setSelected(null);
              setGlobalCardSelected(false);
              setGlobalSubtitlesSelected(false);
            }}
          />
        )}
      </div>
    </section>
  );
};

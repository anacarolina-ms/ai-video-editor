import type { CutSegmentItem, WordItem } from "./api";

/**
 * Determina quais palavras estão mantidas com base nos `segments` atuais do EditPlan.
 */
export function computeKeptWordIndices(
  words: WordItem[],
  segments: CutSegmentItem[]
): Set<number> {
  const kept = new Set<number>();
  words.forEach((w, idx) => {
    const mid = (w.start + w.end) / 2;
    const inside = segments.some((seg) => mid >= seg.start - 0.02 && mid <= seg.end + 0.02);
    if (inside) {
      kept.add(idx);
    }
  });
  return kept;
}

/**
 * Converte o conjunto de palavras mantidas em `CutSegment[]` limpos e fundidos.
 */
export function buildSegmentsFromKeptWords(
  words: WordItem[],
  keptIndices: Set<number>,
  videoDuration: number,
  options?: { leadPadSec?: number; tailPadSec?: number; mergeGapSec?: number }
): CutSegmentItem[] {
  const leadPad = options?.leadPadSec ?? 0.08;
  const tailPad = options?.tailPadSec ?? 0.16;
  const mergeGap = options?.mergeGapSec ?? 0.35;

  const rawRanges: Array<{ start: number; end: number }> = [];
  words.forEach((w, idx) => {
    if (!keptIndices.has(idx)) return;
    const start = Math.max(0, w.start - leadPad);
    const end = Math.min(videoDuration, w.end + tailPad);
    if (end - start >= 0.08) {
      rawRanges.push({ start, end });
    }
  });

  if (rawRanges.length === 0) {
    return [{ start: 0, end: Math.max(0.2, videoDuration), reason: "Vídeo completo" }];
  }

  rawRanges.sort((a, b) => a.start - b.start);
  const merged: CutSegmentItem[] = [];
  for (const r of rawRanges) {
    const prev = merged[merged.length - 1];
    if (prev && r.start <= prev.end + mergeGap) {
      prev.end = Number(Math.max(prev.end, r.end).toFixed(3));
    } else {
      merged.push({
        start: Number(r.start.toFixed(3)),
        end: Number(r.end.toFixed(3)),
        reason: "Seleção manual pela transcrição",
        zoom: 1.0,
        camera_motion: "none",
      });
    }
  }
  return merged;
}

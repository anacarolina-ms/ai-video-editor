import React, { useMemo, useState } from "react";
import type { SubtitleReplacementItem, WordItem } from "../api";
import { Badge, Button } from "../design-system";

export interface TranscriptPanelProps {
  words: WordItem[];
  keptWords: Set<number>;
  hesitationSet: Set<number>;
  replacements: SubtitleReplacementItem[];
  busy: boolean;
  onToggleWord: (idx: number) => void;
  onCutHesitations: () => void;
  onUpsertReplacement: (wrong: string, correct: string) => void;
  onRemoveReplacement: (wrong: string) => void;
  onApplyCuts: () => void;
}

function normalizeToken(raw: string): string {
  return raw.replace(/^[\s.,!?;:"'()[\]-]+|[\s.,!?;:"'()[\]-]+$/g, "");
}

export const TranscriptPanel: React.FC<TranscriptPanelProps> = ({
  words,
  keptWords,
  hesitationSet,
  replacements,
  busy,
  onToggleWord,
  onCutHesitations,
  onUpsertReplacement,
  onRemoveReplacement,
  onApplyCuts,
}) => {
  const [mode, setMode] = useState<"cut" | "fix">("cut");
  const [editingWord, setEditingWord] = useState<string | null>(null);
  const [correctionInput, setCorrectionInput] = useState("");

  const replacementMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const rep of replacements) {
      map.set(rep.wrong.trim().toLowerCase(), rep.correct.trim());
    }
    return map;
  }, [replacements]);

  const handleWordClick = (idx: number, rawWord: string) => {
    if (mode === "cut") {
      onToggleWord(idx);
      return;
    }
    const clean = normalizeToken(rawWord) || rawWord.trim();
    if (!clean) return;
    setEditingWord(clean);
    setCorrectionInput(replacementMap.get(clean.toLowerCase()) || clean);
  };

  const handleConfirmFix = (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingWord) return;
    const trimmed = correctionInput.trim();
    if (!trimmed || trimmed === editingWord) {
      setEditingWord(null);
      return;
    }
    onUpsertReplacement(editingWord, trimmed);
    setEditingWord(null);
    setCorrectionInput("");
  };

  return (
    <div
      role="tabpanel"
      id="panel-transcript"
      aria-labelledby="tab-transcript"
      className="ds-field"
      style={{ gap: "12px" }}
    >
      <div className="ds-actions-row" style={{ justifyContent: "space-between" }}>
        <div className="ds-actions-row">
          <Button
            size="sm"
            variant={mode === "cut" ? "primary" : "default"}
            aria-pressed={mode === "cut"}
            onClick={() => {
              setMode("cut");
              setEditingWord(null);
            }}
          >
            Cortar
          </Button>
          <Button
            size="sm"
            variant={mode === "fix" ? "primary" : "default"}
            aria-pressed={mode === "fix"}
            onClick={() => setMode("fix")}
          >
            Corrigir palavra
          </Button>
          <Button
            size="sm"
            variant="pink"
            disabled={busy || hesitationSet.size === 0}
            onClick={onCutHesitations}
          >
            Hesitações ({hesitationSet.size})
          </Button>
        </div>

        <div className="ds-actions-row">
          <Badge tone="neutral">
            {keptWords.size}/{words.length}
          </Badge>
          <Button size="sm" variant="primary" disabled={busy || words.length === 0} onClick={onApplyCuts}>
            Aplicar alterações
          </Button>
        </div>
      </div>

      <p className="ds-muted">
        {mode === "cut"
          ? "Toque em uma palavra para cortar ou restaurar. Hesitações aparecem em rosa claro."
          : "Toque em uma palavra transcrita errada (ex: Isara) para corrigir nas legendas mantendo a sincronia."}
      </p>

      {editingWord && (
        <form className="ds-inline-editor" onSubmit={handleConfirmFix} aria-label="Corrigir palavra da transcrição">
          <span className="ds-muted">
            <strong style={{ color: "var(--text-primary)" }}>{editingWord}</strong> →
          </span>
          <label htmlFor="word-fix-input" className="sr-only">
            Palavra corrigida
          </label>
          <input
            id="word-fix-input"
            className="ds-input"
            type="text"
            autoFocus
            value={correctionInput}
            onChange={(e) => setCorrectionInput(e.target.value)}
            placeholder="Digite a grafia correta..."
          />
          <Button size="sm" variant="primary" type="submit">
            Salvar palavra
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setEditingWord(null)}>
            Cancelar
          </Button>
        </form>
      )}

      {replacements.length > 0 && (
        <div className="ds-actions-row" aria-label="Correções ortográficas ativas">
          {replacements.map((rep) => (
            <span key={rep.wrong} className="ds-chip-pill">
              <span>
                {rep.wrong} → <strong>{rep.correct}</strong>
              </span>
              <button
                type="button"
                aria-label={`Remover correção de ${rep.wrong}`}
                onClick={() => onRemoveReplacement(rep.wrong)}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      )}

      <div className="ds-word-cloud" role="group" aria-label="Palavras da transcrição">
        {words.map((w, idx) => {
          const isKept = keptWords.has(idx);
          const isHes = hesitationSet.has(idx);
          const clean = normalizeToken(w.word);
          const corrected = clean ? replacementMap.get(clean.toLowerCase()) : undefined;
          const displayWord = corrected ? w.word.replace(clean, corrected) : w.word;
          return (
            <button
              key={`${idx}-${w.start}`}
              type="button"
              aria-pressed={mode === "cut" ? isKept : undefined}
              className={`ds-word-chip ${isKept ? "" : "ds-word-chip--cut"} ${isHes ? "ds-word-chip--hesitation" : ""} ${corrected ? "ds-word-chip--corrected" : ""}`.trim()}
              onClick={() => handleWordClick(idx, w.word)}
              title={
                corrected
                  ? `Original: ${w.word} (${w.start.toFixed(2)}s – ${w.end.toFixed(2)}s)`
                  : `${w.start.toFixed(2)}s – ${w.end.toFixed(2)}s`
              }
            >
              {displayWord}
            </button>
          );
        })}
      </div>
    </div>
  );
};

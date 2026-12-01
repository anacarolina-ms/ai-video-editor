import React from "react";
import type { StageSpecItem } from "../api";
import { Button } from "../design-system";

export interface StagesPanelProps {
  stages: StageSpecItem[];
  instruction: string;
  busy: boolean;
  hasProject: boolean;
  onInstructionChange: (value: string) => void;
  onRunStage: (stageId: string) => void;
}

export const StagesPanel: React.FC<StagesPanelProps> = ({
  stages,
  instruction,
  busy,
  hasProject,
  onInstructionChange,
  onRunStage,
}) => (
  <div role="tabpanel" id="panel-stages" aria-labelledby="tab-stages" className="ds-field" style={{ gap: "12px" }}>
    <div className="ds-field">
      <label htmlFor="stage-instruction" className="ds-label">
        Instrução opcional para a IA
      </label>
      <textarea
        id="stage-instruction"
        className="ds-textarea"
        placeholder="Deixe vazio para usar o padrão editorial da etapa ou descreva seu ajuste..."
        value={instruction}
        onChange={(e) => onInstructionChange(e.target.value)}
      />
    </div>

    <div className="ds-field" style={{ gap: "8px" }}>
      {stages.map((st) => (
        <article key={st.id} className="ds-stage-item">
          <div>
            <h3 style={{ margin: 0, fontSize: "0.9rem", fontWeight: 650 }}>{st.title_pt}</h3>
            <p className="ds-muted" style={{ marginTop: "2px" }}>
              {st.description_pt}
            </p>
          </div>
          <Button
            size="sm"
            variant="primary"
            disabled={busy || !hasProject}
            onClick={() => onRunStage(st.id)}
          >
            Executar
          </Button>
        </article>
      ))}
    </div>
  </div>
);

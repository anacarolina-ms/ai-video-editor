import React from "react";
import { Button } from "../design-system";

export interface JsonPanelProps {
  value: string;
  busy: boolean;
  onChange: (next: string) => void;
  onApply: () => void;
}

export const JsonPanel: React.FC<JsonPanelProps> = ({ value, busy, onChange, onApply }) => (
  <div role="tabpanel" id="panel-json" aria-labelledby="tab-json" className="ds-field" style={{ gap: "12px" }}>
    <label htmlFor="plan-json-editor" className="ds-label">
      EditPlan JSON (avançado)
    </label>
    <textarea
      id="plan-json-editor"
      className="ds-textarea ds-textarea--mono"
      spellCheck={false}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
    <Button variant="primary" disabled={busy} onClick={onApply}>
      Aplicar JSON no plano
    </Button>
  </div>
);

export default JsonPanel;

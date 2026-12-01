import React, { useState } from "react";
import type { ExporterSpecItem, ProjectDetail, ProjectSummary } from "../api";
import { Badge, Button, IconMoon, IconSend, IconSun, IconUndo, useTheme } from "../design-system";

export interface StudioHeaderProps {
  projects: ProjectSummary[];
  selectedId: string;
  detail: ProjectDetail | null;
  exporters: ExporterSpecItem[];
  busy: boolean;
  onSelectProject: (projectId: string) => void;
  onBuildProxy: () => void;
  onUndo: () => void;
  onExport: (target: "clean_bundle" | "capcut_local" | "capcut_cloud") => void;
  onSendTelegram: () => void;
  onRender4k: () => void;
}

export const StudioHeader: React.FC<StudioHeaderProps> = ({
  projects,
  selectedId,
  detail,
  exporters,
  busy,
  onSelectProject,
  onBuildProxy,
  onUndo,
  onExport,
  onSendTelegram,
  onRender4k,
}) => {
  const { theme, toggleTheme } = useTheme();
  const [exportTarget, setExportTarget] = useState<"clean_bundle" | "capcut_local" | "capcut_cloud">(
    "capcut_local"
  );

  return (
    <header className="ds-header" role="banner">
      <div className="ds-header-top">
        <div className="ds-brand">
          <span className="ds-brand-dot" aria-hidden="true" />
          <span>Editor Studio</span>
        </div>

        <Button
          size="sm"
          variant="ghost"
          onClick={toggleTheme}
          aria-pressed={theme === "dark"}
          aria-label={theme === "dark" ? "Ativar modo claro" : "Ativar modo escuro"}
        >
          {theme === "dark" ? <><IconSun /> Light</> : <><IconMoon /> Dark</>}
        </Button>
      </div>

      <div className="ds-header-project">
        <label htmlFor="project-select" className="sr-only">
          Selecionar projeto
        </label>
        <select
          id="project-select"
          className="ds-select ds-select--inline"
          value={selectedId}
          onChange={(e) => onSelectProject(e.target.value)}
          disabled={projects.length === 0}
        >
          {projects.length === 0 && <option value="">Sem projetos</option>}
          {projects.map((p) => (
            <option key={p.project_id} value={p.project_id}>
              {p.project_id} • v{p.version_count}
            </option>
          ))}
        </select>

        {detail && (
          <Badge tone={detail.proxy_ready ? "lime" : "neutral"}>
            v{detail.versions.length || 0} • {detail.proxy_ready ? "540p" : "Bruto"}
          </Badge>
        )}
      </div>

      <nav className="ds-header-actions" aria-label="Ações do projeto">
        {exporters.length > 0 && (
          <div className="ds-header-export">
            <label htmlFor="export-target" className="sr-only">
              Destino de exportação
            </label>
            <select
              id="export-target"
              className="ds-select"
              value={exportTarget}
              onChange={(e) =>
                setExportTarget(e.target.value as "clean_bundle" | "capcut_local" | "capcut_cloud")
              }
              disabled={busy || !detail}
            >
              {exporters.map((exp) => (
                <option key={exp.target} value={exp.target}>
                  {exp.label_pt}
                </option>
              ))}
            </select>
            <Button
              size="sm"
              disabled={busy || !detail}
              onClick={() => onExport(exportTarget)}
            >
              Exportar
            </Button>
          </div>
        )}

        <div className="ds-header-cta-grid">
          <Button
            size="sm"
            disabled={busy || !detail || detail.versions.length < 2}
            onClick={onUndo}
            aria-label="Desfazer última versão do plano"
          >
            <IconUndo /> Desfazer
          </Button>

          {detail && !detail.proxy_ready && (
            <Button size="sm" variant="pink" disabled={busy} onClick={onBuildProxy}>
              Proxy 540p
            </Button>
          )}

          <Button
            size="sm"
            variant="pink"
            disabled={busy || !detail}
            onClick={onSendTelegram}
            title="Renderiza prévia 720p do plano atual e envia no seu Telegram"
          >
            <IconSend /> Telegram
          </Button>

          <Button size="sm" variant="primary" disabled={busy || !detail} onClick={onRender4k}>
            Render 4K
          </Button>
        </div>
      </nav>
    </header>
  );
};

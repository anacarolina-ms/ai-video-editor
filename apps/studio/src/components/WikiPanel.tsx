import React, { useEffect, useMemo, useState } from "react";
import { studioApi } from "../api";
import { Badge, Button } from "../design-system";

interface JsonSchemaNode {
  title?: string;
  description?: string;
  type?: string;
  enum?: unknown[];
  default?: unknown;
  minimum?: number;
  maximum?: number;
  exclusiveMinimum?: number;
  items?: JsonSchemaNode;
  $ref?: string;
  anyOf?: JsonSchemaNode[];
  properties?: Record<string, JsonSchemaNode>;
  required?: string[];
  $defs?: Record<string, JsonSchemaNode>;
}

interface WikiSection {
  id: string;
  label: string;
  description: string;
  node?: JsonSchemaNode;
}

const SNIPPETS: Array<{ title: string; description: string; json: string }> = [
  {
    title: "Card 3:4 + Legenda acima",
    description: "Vídeo 3:4 encostado na base com fundo rosa claro e legenda centralizada logo acima.",
    json: JSON.stringify(
      {
        framed_card: {
          enabled: true,
          background_preset: "soft_pink",
          card_aspect: "bottom_3x4",
          card_width_ratio: 0.9,
          text_color: "black",
        },
        subtitles: {
          enabled: true,
          style: "above_video_centered",
          accent_color: "olive",
        },
      },
      null,
      2
    ),
  },
  {
    title: "Janela Retrô (Win95)",
    description: "Caixa estilo Windows 95 digitada letra por letra na timeline pós-corte.",
    json: JSON.stringify(
      {
        retro_windows: [
          {
            style: "win95",
            title: "dica.exe",
            text: "Salve esse prompt antes de fechar!",
            start: 2.0,
            end: 5.5,
            position: "top_right",
            icon: "info",
            accent_color: "soft_pink",
          },
        ],
      },
      null,
      2
    ),
  },
  {
    title: "Snap Zoom + Impact Word",
    description: "Punch-in rápido de câmera sincronizado com palavra de impacto em verde limão.",
    json: JSON.stringify(
      {
        camera_cues: [{ kind: "snap_zoom", start: 1.5, end: 3.0, target_scale: 1.15 }],
        text_overlays: [
          {
            text: "ATENÇÃO",
            kind: "impact_word",
            start: 1.5,
            end: 2.6,
            position: "center",
            accent_color: "lime",
          },
        ],
      },
      null,
      2
    ),
  },
];

function extractTypeLabel(node: JsonSchemaNode): string {
  if (node.$ref) return node.$ref.split("/").pop() || "object";
  if (node.enum) return "enum";
  if (node.type === "array" && node.items) {
    return `${extractTypeLabel(node.items)}[]`;
  }
  if (node.anyOf) {
    return node.anyOf
      .map((branch) => extractTypeLabel(branch))
      .filter(Boolean)
      .join(" | ");
  }
  return node.type || "any";
}

function extractEnumValues(node: JsonSchemaNode): string[] {
  if (Array.isArray(node.enum)) {
    return node.enum.map((v) => String(v));
  }
  if (Array.isArray(node.anyOf)) {
    for (const branch of node.anyOf) {
      if (Array.isArray(branch.enum)) {
        return branch.enum.map((v) => String(v));
      }
    }
  }
  return [];
}

export const WikiPanel: React.FC = () => {
  const [schema, setSchema] = useState<JsonSchemaNode | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string>("EditPlan");
  const [copiedTitle, setCopiedTitle] = useState("");

  useEffect(() => {
    let active = true;
    studioApi
      .getEditPlanSchema()
      .then((data) => {
        if (active) setSchema(data as JsonSchemaNode);
      })
      .catch((err) => {
        if (active) setError(String(err));
      });
    return () => {
      active = false;
    };
  }, []);

  const allSections = useMemo<WikiSection[]>(() => {
    const list: WikiSection[] = [
      {
        id: "__snippets__",
        label: "Exemplos JSON",
        description: "Blocos prontos para copiar e colar na aba JSON.",
      },
    ];
    if (!schema) return list;

    list.push({
      id: "EditPlan",
      label: "EditPlan (Raiz)",
      description: schema.description || "Estrutura principal do plano de edição.",
      node: schema,
    });

    const defs = schema.$defs || {};
    for (const [defName, defNode] of Object.entries(defs)) {
      list.push({
        id: defName,
        label: defName,
        description: defNode.description || "",
        node: defNode,
      });
    }
    return list;
  }, [schema]);

  const searchResults = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q || !schema) return null;

    const hits: Array<{
      sectionName: string;
      propName: string;
      required: boolean;
      node: JsonSchemaNode;
    }> = [];

    for (const sec of allSections) {
      if (!sec.node?.properties) continue;
      const reqSet = new Set(sec.node.required || []);
      for (const [propName, propNode] of Object.entries(sec.node.properties)) {
        const enums = extractEnumValues(propNode).join(" ").toLowerCase();
        const desc = (propNode.description || "").toLowerCase();
        if (
          sec.label.toLowerCase().includes(q) ||
          propName.toLowerCase().includes(q) ||
          desc.includes(q) ||
          enums.includes(q)
        ) {
          hits.push({
            sectionName: sec.label,
            propName,
            required: reqSet.has(propName),
            node: propNode,
          });
        }
      }
    }
    return hits;
  }, [allSections, query, schema]);

  const activeSection = useMemo(
    () => allSections.find((s) => s.id === selectedId) || allSections[0],
    [allSections, selectedId]
  );

  const handleCopy = async (title: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedTitle(title);
      setTimeout(() => setCopiedTitle(""), 1800);
    } catch {
      // Fallback silencioso caso clipboard esteja bloqueado em HTTP LAN
    }
  };

  const renderPropCard = (
    propName: string,
    propNode: JsonSchemaNode,
    isRequired: boolean,
    sectionPrefix?: string
  ) => {
    const typeLabel = extractTypeLabel(propNode);
    const enumVals = extractEnumValues(propNode);
    const bounds: string[] = [];
    if (propNode.minimum !== undefined) bounds.push(`min: ${propNode.minimum}`);
    if (propNode.exclusiveMinimum !== undefined) bounds.push(`> ${propNode.exclusiveMinimum}`);
    if (propNode.maximum !== undefined) bounds.push(`max: ${propNode.maximum}`);
    if (propNode.default !== undefined) bounds.push(`padrão: ${JSON.stringify(propNode.default)}`);

    return (
      <article key={`${sectionPrefix || ""}-${propName}`} className="ds-wiki-prop">
        <div className="ds-actions-row" style={{ justifyContent: "space-between" }}>
          <code style={{ fontWeight: 700, fontSize: "0.85rem", wordBreak: "break-word" }}>
            {sectionPrefix ? `${sectionPrefix}.` : ""}
            {propName}
            {isRequired ? " *" : ""}
          </code>
          <Badge tone="olive">{typeLabel}</Badge>
        </div>

        {propNode.description && <p className="ds-muted">{propNode.description}</p>}

        {bounds.length > 0 && (
          <p className="ds-muted" style={{ fontFamily: "var(--font-mono)", fontSize: "0.75rem" }}>
            {bounds.join(" • ")}
          </p>
        )}

        {enumVals.length > 0 && (
          <div className="ds-actions-row">
            {enumVals.map((val) => (
              <Badge key={val} tone="pink">
                {val}
              </Badge>
            ))}
          </div>
        )}
      </article>
    );
  };

  return (
    <div
      role="tabpanel"
      id="panel-wiki"
      aria-labelledby="tab-wiki"
      className="ds-field"
      style={{ gap: "12px" }}
    >
      <div className="ds-form-grid" style={{ flexShrink: 0 }}>
        <div className="ds-field">
          <label htmlFor="wiki-search" className="ds-label">
            Buscar campo ou valor
          </label>
          <input
            id="wiki-search"
            type="search"
            className="ds-input"
            placeholder="Ex: framed_card, warm_film, soft_pink..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        <div className="ds-field">
          <label htmlFor="wiki-section-select" className="ds-label">
            Bloco do contrato
          </label>
          <select
            id="wiki-section-select"
            className="ds-select"
            value={selectedId}
            onChange={(e) => {
              setQuery("");
              setSelectedId(e.target.value);
            }}
          >
            {allSections.map((sec) => (
              <option key={sec.id} value={sec.id}>
                {sec.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      <p className="ds-muted" style={{ flexShrink: 0 }}>
        <strong>Timelines:</strong> <code>segments</code> usa segundos do vídeo{" "}
        <strong>original</strong>; todos os demais cues usam segundos <strong>pós-corte</strong>.
      </p>

      {error && <div className="ds-banner ds-banner--error">{error}</div>}
      {!schema && !error && <p className="ds-muted">Carregando contrato JSON do servidor...</p>}

      {/* Modo Busca Global */}
      {searchResults !== null && (
        <div className="ds-wiki-content">
          <div className="ds-wiki-section-head">
            <strong style={{ fontSize: "0.9rem" }}>Resultados para “{query.trim()}”</strong>
            <Badge tone="lime">{searchResults.length} campos</Badge>
          </div>
          {searchResults.length === 0 ? (
            <p className="ds-muted">Nenhum campo ou valor encontrado.</p>
          ) : (
            searchResults.map((hit) =>
              renderPropCard(hit.propName, hit.node, hit.required, hit.sectionName)
            )
          )}
        </div>
      )}

      {/* Modo Seção Selecionada (espaçoso, sem accordion espremido) */}
      {searchResults === null && activeSection && (
        <div className="ds-wiki-content">
          <div className="ds-wiki-section-head">
            <div>
              <h3 style={{ margin: 0, fontSize: "0.98rem", fontWeight: 700 }}>
                {activeSection.label}
              </h3>
              {activeSection.description && (
                <p className="ds-muted" style={{ marginTop: "2px" }}>
                  {activeSection.description}
                </p>
              )}
            </div>
            {activeSection.node?.properties && (
              <Badge tone="lime">
                {Object.keys(activeSection.node.properties).length} campos
              </Badge>
            )}
          </div>

          {activeSection.id === "__snippets__" ? (
            SNIPPETS.map((snip) => (
              <article key={snip.title} className="ds-wiki-prop">
                <div className="ds-actions-row" style={{ justifyContent: "space-between" }}>
                  <div>
                    <strong style={{ fontSize: "0.88rem" }}>{snip.title}</strong>
                    <p className="ds-muted" style={{ marginTop: "2px" }}>
                      {snip.description}
                    </p>
                  </div>
                  <Button size="sm" variant="primary" onClick={() => void handleCopy(snip.title, snip.json)}>
                    {copiedTitle === snip.title ? "Copiado!" : "Copiar JSON"}
                  </Button>
                </div>
                <pre className="ds-wiki-code">{snip.json}</pre>
              </article>
            ))
          ) : (
            Object.entries(activeSection.node?.properties || {}).map(([propName, propNode]) => {
              const isRequired = (activeSection.node?.required || []).includes(propName);
              return renderPropCard(propName, propNode, isRequired);
            })
          )}
        </div>
      )}
    </div>
  );
};

export default WikiPanel;

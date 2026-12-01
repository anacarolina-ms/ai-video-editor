# System Design — AI Video Editor Bot (v2: Staged Workflow, Exporters & Web Studio)

> **Branch:** `feat/staged-workflow-web-studio`  
> **Base:** Evolução incremental sobre a v1 ([`system_design_v1.md`](system_design_v1.md)) sem quebra de retrocompatibilidade.  
> **Status:** Aprovado para implementação em commits reversíveis (Conventional Commits).

---

## 1. Motivação & Objetivos

Na v1, o pipeline executava a edição de ponta a ponta em um único bloco monolítico (`TRANSCRIBED -> EditPlan completo -> Render 720p -> Render 4K`), controlado exclusivamente via Telegram.  
Na **v2**, evoluímos o sistema em **3 pilares aditivos**, mantendo o `EditPlan` Pydantic como fonte única de verdade e o SQLite (`temp/state.db`) como camada transacional compartilhada:

1. **Edição em Etapas (*Staged Workflow*):** permite gerar ou refinar o `EditPlan` em fases isoladas (**Roteiro & Cortes → Legendas → Câmera & Áudio → Visual & Polimento**), preservando o modo "tudo de uma vez" (`full`) e o versionamento `/desfazer`.
2. **Exportação Pluggable (`exporters/` — Strategy Pattern):** permite sair para editores externos em **qualquer etapa** sem renderizar efeitos queimados indesejados:
   - `CleanBundleExporter` (MP4 cortado limpo + `.srt` sincronizado + stems de áudio — universal para CapCut/Premiere/DaVinci).
   - `CapCutLocalDraftExporter` (gera pasta de rascunho local `draft_content.json` + `draft_meta_info.json` em modo *write-only* para CapCut Desktop Windows com cortes reais, faixas de áudio/SFX e legendas nativas).
   - `CapCutCloudExporter` (prepara pacote `stdraft` + ponte opcional para o conector oficial `external_mcp` / `capcut-x-codex` no CapCut Web/Mobile).
3. **Web Studio Local em Tempo Real (`web_api.py` + `studio/`):** janela web responsiva (PC, tablet e celular na rede Wi-Fi de casa via `0.0.0.0:8765` + token) usando **`@remotion/player`** rodando o **mesmo `remotion/src/MainVideo.tsx`** sobre um **proxy 540p H.264** gerado via FFmpeg — mantendo 100% dos efeitos Remotion ao vivo com custo zero de nuvem.

---

## 2. Requisitos Funcionais (RF-v2)

| ID | Requisito | Critério de Aceite |
| --- | --- | --- |
| **RF-07** | **Edição em Etapas com Escopo Isolado** | Executar o `AIDirector` em `rough_cut`, `subtitles`, `pacing_audio`, `visual_polish` ou `full`, fazendo merge seguro sobre o `EditPlan` anterior (sem sobrescrever etapas já aprovadas) e salvando nova versão em `plan_versions` com metadado `stage`. |
| **RF-08** | **Proxy 540p para Edição Fluida** | Gerar proxy H.264 leve (`proxy_540p.mp4`, GOP curto) sob demanda ou na ingestão para scrubbing instantâneo no navegador/tablet, sem nunca modificar o vídeo bruto 4K imutável. |
| **RF-09** | **Exporters Pluggable (`BaseExporter`)** | Exportar qualquer projeto/etapa via `CleanBundleExporter`, `CapCutLocalDraftExporter` ou `CapCutCloudExporter` atrás da mesma interface `BaseExporter`. |
| **RF-10** | **Web Studio Local + LAN** | Visualizar o `EditPlan` em tempo real no `@remotion/player`, clicar em palavras da transcrição para cortar/restaurar trechos, ajustar legendas/overlays/estilos e salvar novas versões direto no SQLite compartilhado com o Telegram. |
| **RF-11** | **Controle Remoto Integrado no Telegram** | Novos comandos `/etapa`, `/exportar` e `/studio` no bot enviam botões de etapa, pacotes de exportação e link autenticado (`http://<IP_LAN>:8765/project/<id>?token=...`). |

---

## 3. Requisitos Não Funcionais (RNF-v2)

| ID | Categoria | Meta / Restrição |
| --- | --- | --- |
| **RNF-07** | **Retrocompatibilidade & Migração Segura** | Migração idempotente do SQLite (`ALTER TABLE ... ADD COLUMN` condicional); `bot.py` continua funcionando mesmo se o Web Studio não estiver rodando. |
| **RNF-08** | **Segurança na LAN** | `web_api.py` exige `STUDIO_ACCESS_TOKEN` (header `X-Studio-Token` ou query `?token=`) quando exposto em `0.0.0.0`; arquivos de mídia continuam protegidos por whitelist por `project_id` (zero path traversal). |
| **RNF-09** | **Fidelidade Visual (Zero Drift)** | O Web Studio importa diretamente `remotion/src/MainVideo.tsx` e `remotion/src/types.ts`, garantindo que o preview no browser e o render 4K final usem exatamente os mesmos componentes React. |
| **RNF-10** | **Isolamento de Falhas em Exporters** | Falha em qualquer exporter (ex: CapCut Desktop não instalado ou CapCut Cloud sem OAuth) retorna diagnóstico claro e nunca interrompe o pipeline core nem o `CleanBundleExporter`. |

---

## 4. Arquitetura Proposta (v2)

```mermaid
flowchart TB
    TG[Telegram Bot\nbot.py] <--> DB[(SQLite StateStore WAL\ncore/state_store.py)]
    WEB[Web Studio UI\nstudio/ - React + @remotion/player\nPC / Tablet / Celular LAN] <-->|REST + Range 206 + Token| API[FastAPI Local\nweb_api.py - 0.0.0.0:8765]
    API <--> DB

    API --> STAGE[Staged Workflow\ncore/stage_workflow.py\n+ ai_director.py]
    TG --> STAGE

    API --> EXP{Exporter Strategy\nexporters/}
    TG --> EXP
    EXP -->|clean_bundle| E1[CleanBundleExporter\nFFmpeg MP4 limpo + .srt + stems]
    EXP -->|capcut_local| E2[CapCutLocalDraftExporter\ndraft_content.json write-only]
    EXP -->|capcut_cloud| E3[CapCutCloudExporter\nstdraft + external_mcp bridge]

    API --> REN[Renderers\nRemotion 4K / FFmpeg]
    TG --> REN
```

---

## 5. Architecture Decision Records (ADRs v2)

- **ADR-05 — Merge por Etapa sobre `EditPlan` único:** em vez de criar 4 schemas desconectados, `core/stage_workflow.py` define exatamente quais campos de `EditPlan` pertencem a cada etapa (`STAGE_FIELDS`) e aplica um merge determinístico sobre o plano atual. Resultado: `/desfazer`, `RemotionRenderer` e `StateStore` funcionam sem reescrita.
- **ADR-06 — Proxy 540p H.264 com GOP curto (`-g 15`) para `@remotion/player`:** evita travamentos de decodificação 4K no Safari/Chrome de tablets e celulares pela rede Wi-Fi, mantendo 100% dos efeitos Remotion renderizados ao vivo em React sobre o proxy e trocando automaticamente para o bruto 4K no render final.
- **ADR-07 — `exporters/` separado de `renderers/`:** renderizar vídeo final (`BaseVideoRenderer`) e exportar artefatos intermediários/projetos editáveis (`BaseExporter`) têm contratos e ciclos de vida diferentes. A separação preserva o Princípio da Responsabilidade Única.
- **ADR-08 — CapCut Desktop em modo *write-only* + CapCut Cloud como bridge:** versões 6.0+ do CapCut Desktop criptografam `draft_content.json` ao *salvar*, mas rascunhos novos em JSON aberto ainda podem ser abertos/convertidos pelo app; ao mesmo tempo, o `CapCutCloudExporter` prepara os arquivos compatíveis com o conector oficial `external_mcp` (suportado no Brasil), e o `CleanBundleExporter` garante fallback universal perpétuo.
- **ADR-09 — Autenticação leve na LAN via `STUDIO_ACCESS_TOKEN`:** permite acessar o Studio em `http://192.168.x.x:8765` no tablet/celular sem precisar de banco de usuários nem servidor externo (e pronto para Tailscale/Cloudflare Tunnel se quiser acesso fora de casa).

---

## 6. Roadmap Futuro (Pós-v2)

- [ ] **Thumbnail Studio local:** aba dedicada no Web Studio para escolher frame `±1`, digitar headline com quebra de linha, aplicar guias `9:16` / `3:4` / `1:1` e baixar PNG limpo sem metadados.
- [ ] **Toggle Antes/Depois de Áudio e Cor** diretamente no player do Web Studio.

---

## 7. Plano de Commits Reversíveis (Conventional Commits)

1. `docs(architecture): add v2 system design RFC for staged workflow, exporters, and web studio`
2. `feat(core): add staged EditPlan workflow, stage scoping, and 540p proxy generator`
3. `feat(exporters): add BaseExporter strategy with CleanBundle, CapCutLocalDraft, and CapCutCloud`
4. `feat(web): add local FastAPI backend for Web Studio with LAN token and Range proxy streaming`
5. `feat(studio): scaffold React + @remotion/player Web Studio with transcript editor and live plan inspector`
6. `feat(bot): integrate staged workflow, exporters, and Web Studio links in Telegram bot`

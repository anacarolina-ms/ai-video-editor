# System Design — AI Video Editor Bot (v1)

> **Branch:** `feat/remotion-engine`  
> **Status:** Aprovado para implementação incremental  
> **Base conceitual:** *Fanout.sh* (Async Work, DB-backed Work Queues, Backpressure, Tail Latency Control) + padrões de *Video Processing Pipelines* do *Medium* (Immutable Raw Source, Pipeline DAG, Checkpointing, Strategy Pattern entre Remotion e FFmpeg).

---

## 1. Requisitos Funcionais (RF)

| ID | Requisito | Critério de Aceite |
| --- | --- | --- |
| **RF-01** | **Ingestão resiliente** | Aceitar vídeo pelo Telegram (≤ 20 MB), link do Google Drive (> 20 MB) ou vídeos mudos (`has_audio=False`), preservando o arquivo bruto imutável até o fim do projeto. |
| **RF-02** | **Transcrição & Revisão Ortográfica** | Extrair *word-level timestamps* (Faster-Whisper) e aplicar revisão ortográfica PT/EN via Gemini mantendo sincronia por palavra. |
| **RF-03** | **Direção Determinística & Loop Iterativo Versionado** | Gerar e versionar `EditPlan` (`v1`, `v2`, `v3`...) via Gemini Flash a partir de texto, voz ou presets 1-clique (`16:9` / `9:16`), permitindo `/desfazer` sem reenviar o vídeo. |
| **RF-04** | **Renderização Pluggable (Remotion + FFmpeg)** | Renderizar prévia **720p** e final **4K** (`--scale=2` no Remotion -> `3840×2160` / `2160×3840`) a partir do **mesmo `EditPlan`**, usando **Remotion** para motion graphics (Terminal glassmorphism, RPG 16-bit, `@remotion/captions` com `spring()`, *impact words*, watermark) e **FFmpeg** para pré-processamento de voz e *fallback* automático. |
| **RF-05** | **Persistência & Checkpointing** | Persistir projetos, versões do `EditPlan`, fila de jobs e checkpoints em SQLite local (`temp/state.db`), sobrevivendo a reinícios do bot. |
| **RF-06** | **Entrega & Limpeza** | Enviar prévia 720p no Telegram, subir o 4K aprovado no Google Drive (upload resumível) devolvendo o link no chat e limpar temporários após sucesso. |

---

## 2. Requisitos Não Funcionais (RNF)

| ID | Categoria | Meta / Restrição |
| --- | --- | --- |
| **RNF-01** | **Latência & Tail Latency** | Timeout rígido por modelo Gemini (`25s`) com cascata automática; progresso em tempo real (`0% -> 100%`) no terminal e no Telegram. |
| **RNF-02** | **Confiabilidade & Fault Isolation** | Falha no motor Remotion aciona *fallback* automático para FFmpeg (`RENDER_FALLBACK_TO_FFMPEG=true`); falhas de rede no Telegram/Drive usam *retry* com backoff; estado persistido em SQLite sobrevive a `Ctrl+C`. |
| **RNF-03** | **Backpressure & Recursos Locais** | Máximo de **1 worker de render pesado simultâneo** na máquina local (evita estourar RAM/VRAM). |
| **RNF-04** | **Idempotência** | O arquivo bruto nunca é modificado; etapas concluídas (transcrição, render 4K) são preservadas por checkpoint para evitar retrabalho em caso de erro de rede. |
| **RNF-05** | **Extensibilidade** | Novos motores de render ou componentes visuais entram atrás de `BaseVideoRenderer` sem alterar `ai_director.py` ou `models.py`. |
| **RNF-06** | **Segurança & Custo Zero** | Acesso restrito a `ALLOWED_USER_ID`; zero `shell=True`; nenhum dado pessoal/credencial versionado; 100% gratuito local (Remotion Free License ≤ 3 pessoas, FFmpeg, Whisper, Gemini AI Studio). |

---

## 3. Conceitos de System Design Aplicados

1. **DB-Backed Work Queue sem infra externa (Fanout.sh):**
   - SQLite (`temp/state.db`) substitui os JSONs soltos e o estado em memória, fornecendo transações ACID, fila FIFO, histórico de versões do `EditPlan` (`/desfazer`) e checkpoints com zero serviços externos.
2. **Immutable Raw Source + Pipeline DAG (Medium):**
   - `INGESTED -> PROBED -> TRANSCRIBED -> PLANNED -> PREVIEW_READY -> RENDERED_4K -> UPLOADED`.
3. **Strategy Pattern + Fallback Isolado (`BaseVideoRenderer`):**
   - `RemotionRenderer`: pré-processa o áudio da voz com FFmpeg (EQ quente + compressor + `loudnorm`) e renderiza vídeo + motion graphics em React/TypeScript via `npx remotion render` usando `calculateMetadata()`, `<OffthreadVideo>` e `--scale` (`0.6667` para 720p, `2` para 4K nativo).
   - `FFmpegRenderer`: encapsula o motor FFmpeg validado na v0 como alternativa selecionável (`RENDER_ENGINE=ffmpeg`) e *fallback* automático.

---

## 4. Arquitetura Proposta (v1)

```mermaid
flowchart TB
    TG[Telegram Bot Adapter\nbot.py] -->|Persiste / Consulta| DB[(SQLite StateStore\ncore/state_store.py)]
    DB --> ORCH[Orquestração & Lock por Usuário]

    ORCH --> S1[1. Ingest & Probe\ndrive_client.py + ffprobe]
    S1 --> S2[2. Transcribe\ntranscriber.py - Faster-Whisper]
    S2 --> S3[3. AI Director\nai_director.py - Gemini Flash Cascade]
    S3 --> ROUTER{Render Strategy\nRENDER_ENGINE}

    ROUTER -->|remotion| REM[RemotionRenderer\nFFmpeg Voice Polish +\nHTTP Range Server efêmero +\nnpx remotion render --scale]
    REM -.->|Fallback automático| FFM[FFmpegRenderer\nvideo_engine.py]
    ROUTER -->|ffmpeg| FFM

    REM --> OUT[720p Preview -> Telegram\n4K Final -> Google Drive]
    FFM --> OUT
```

---

## 5. Architecture Decision Records (ADRs)

- **ADR-01 — SQLite local vs. Redis/RabbitMQ:** `sqlite3` (std lib) garante persistência, fila FIFO, versionamento de planos e checkpointing sem exigir Docker/Redis na máquina pessoal.
- **ADR-02 — Strategy Pattern (`RemotionRenderer` + `FFmpegRenderer`):** mantém ambos atrás de `BaseVideoRenderer`, selecionável via `RENDER_ENGINE=remotion|ffmpeg` e com `RENDER_FALLBACK_TO_FFMPEG=true`.
- **ADR-03 — Servidor HTTP local efêmero com HTTP `Range`:** o `RemotionRenderer` sobe um servidor read-only em `127.0.0.1:<porta_aleatoria>` apenas durante o render para servir o vídeo bruto, áudio polido e insumos para `<OffthreadVideo>`/`<Audio>` sem copiar arquivos gigantes para `remotion/public/`.
- **ADR-04 — Setup Windows do Remotion (`chrome-headless-shell` + `--scale`):**
  - `npx remotion browser ensure` pré-baixa o Chrome Headless Shell no setup.
  - A composição é desenhada em `1920×1080` (16:9) ou `1080×1920` (9:16) e escalada via `--scale=0.6667` (prévia 720p) e `--scale=2` (final 4K `3840×2160` / `2160×3840`).
  - Quando `--crf` é usado, evitamos `--hardware-acceleration=required` (que na doc oficial do Remotion exige `--video-bitrate` em vez de `--crf`).

---

## 6. Plano de Trabalho (Conventional Commits Reversíveis)

Cada commit abaixo é autocontido, testável e pode ser revertido isoladamente com `git revert <sha>`:

1. `docs(architecture): add v1 system design RFC and implementation roadmap`
2. `feat(core): add SQLite state store with plan versioning and job queue`
3. `refactor(renderers): introduce BaseVideoRenderer strategy and FFmpegRenderer`
4. `feat(remotion): scaffold React/TypeScript video composition and motion components`
5. `feat(renderers): add RemotionRenderer with ephemeral Range HTTP server and fallback`
6. `feat(bot): integrate SQLite state store, undo command, and pluggable renderers`

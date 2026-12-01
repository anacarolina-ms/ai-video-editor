# Telegram AI Video Editor Bot (v1)

Bot local em Python 3.12 + React/TypeScript que atua como editor de vídeo automatizado por IA diretamente no Telegram — combinando **Faster-Whisper**, **Gemini API (`google-genai`)**, **Remotion (Motion Graphics)**, **FFmpeg (Áudio & Fallback)**, **SQLite** e **Google Drive API v3** com custo zero de servidor.

> **Evolução técnica (v0 → v1):** a v0 nasceu como um experimento de *vibe-coding* validado em vídeos reais. Na **v1**, aplicamos conceitos formais de **System Design** (veja o RFC completo em [`docs/architecture/system_design_v1.md`](docs/architecture/system_design_v1.md)): persistência transacional em **SQLite** com versionamento de planos (`/desfazer`) e *checkpoints* de render 4K, arquitetura de renderizadores plugáveis (*Strategy Pattern*) com **Remotion** como motor principal e **FFmpeg** para polimento de voz + *fallback* automático.

---

## Principais Recursos (v1)

- **Acesso privado (single-user):** responde exclusivamente ao `ALLOWED_USER_ID` configurado no `.env`, ignorando qualquer outro usuário.
- **Persistência SQLite + `/desfazer` + Checkpoints (`core/state_store.py`):** estado do projeto, fila de jobs e histórico completo de versões do `EditPlan` (`v1`, `v2`, ...) sobrevivem a reinícios; se o upload do 4K no Drive falhar por oscilação de rede, basta reaprovar para retomar apenas o upload sem re-renderizar.
- **Entrada flexível:** recebe vídeos diretamente no Telegram (≤ 20 MB) ou via link do **Google Drive** (para vídeos maiores / 4K), inclusive vídeos mudos (`has_audio=False`).
- **Transcrição local acelerada (Faster-Whisper):** extrai *word-level timestamps* de vídeos e transcreve pedidos enviados por áudio de voz no Telegram (CUDA automático com *fallback* para CPU `int8`).
- **Diretor de Edição com Gemini Flash (auto-discovery + cascata):** descobre automaticamente os modelos `gemini-*-flash` mais recentes disponíveis na conta e faz *failover* automático em caso de pico (`503`/`504`/`429`), usando *Structured Outputs* (Pydantic JSON Schema).
- **Motor Principal Remotion (`renderers/remotion_renderer.py` + `remotion/`):**
  - Motion graphics em React/TypeScript com física `spring()`, *glassmorphism* (`TerminalIntro`), diálogo 16-bit (`RpgIntro`), legendas animadas palavra-por-palavra (`AnimatedCaptions`), palavras de impacto cinéticas (`ImpactWords`) e assinatura (`Watermark`).
  - Servidor HTTP local efêmero (`EphemeralMediaServer`) com suporte completo a `Range` (`206 Partial Content`) e whitelist estrita de arquivos.
  - Prévia rápida em **720p** (`--scale=0.6667 --crf=28`) e exportação **4K real** (`--scale=2 --crf=18`).
- **Motor FFmpeg (`renderers/ffmpeg_renderer.py` + `video_engine.py`):** pré-processa a trilha de voz (`equalizer` + `acompressor` + `loudnorm`) e atua como *fallback* automático caso `RENDER_FALLBACK_TO_FFMPEG=true` (ou motor único se `RENDER_ENGINE=ffmpeg`).
- **Presets de 1 clique (`brand_presets.json`):** envie um vídeo sem legenda e escolha entre **Padrão YouTube (16:9)** ou **Padrão Shorts (9:16)**.

---

## Arquitetura do Projeto (Monorepo Modular — Hexagonal)

```text
├── apps/
│   ├── bot/main.py               # Driving Adapter: Bot Telegram assíncrono (/etapa, /exportar, /studio, /desfazer)
│   ├── web_api/main.py           # Driving Adapter: FastAPI local (LAN + Token + Range 206 + Remotion props)
│   └── studio/                   # Frontend Web Studio (React + Vite + @remotion/player + Design System Light/Dark)
├── packages/
│   ├── core/                     # Domínio: StateStore SQLite (WAL), Staged Workflow, AudioCutRefiner
│   ├── renderers/                # Driven Adapter: BaseVideoRenderer, RemotionRenderer, FFmpegRenderer, MediaServer
│   ├── exporters/                # Driven Adapter: CleanBundle, CapCutLocalDraft, CapCutCloud
│   └── remotion/                 # Composição React/TypeScript compartilhada (MainVideo, Captions, Cards, Retro...)
├── bot.py                        # Entrypoint raiz retrocompatível (`python bot.py`)
├── web_api.py                    # Entrypoint raiz retrocompatível (`python web_api.py`)
├── config.py                     # Carregamento do .env, caminhos, LAN URL e logging
├── check_env.py                  # Validador de ambiente (Python, FFmpeg, Node/Remotion, GPU, .env, OAuth)
├── models.py                     # Schemas Pydantic (Transcript, EditPlan, Cues, ProjectState)
├── docs/
│   ├── architecture/
│   │   ├── system_design_v1.md   # RFC v1 (SQLite, Strategy Pattern, Remotion)
│   │   └── system_design_v2.md   # RFC v2 (Staged Workflow, Exporters, Web Studio)
│   └── reference/
│       └── edit_plan_contract.md # Wiki completa do contrato JSON do EditPlan
├── transcriber.py                # Faster-Whisper (CUDA/CPU) via PCM WAV + numpy
├── ai_director.py                # Google GenAI com cascata automática de Gemini Flash + escopo por etapa
├── subtitle_builder.py           # Remapeamento pós-corte, revisão ortográfica e geração .ass
├── video_engine.py               # Wrapper FFmpeg assíncrono (720p/4K, progresso, overlays, áudio)
├── drive_client.py               # Google Drive API v3 (OAuth 2.0, sync de pastas, upload 4K)
├── assets_manager.py             # Indexação e busca por relevância dos insumos (catalog.json)
└── tests/                        # Suíte de testes unitários (pytest)
```

---

## Setup Completo (Passo a Passo)

### 1. Pré-requisitos

Instale **Python 3.12** e **FFmpeg** (no Windows, via PowerShell):

```powershell
winget install -e --id Python.Python.3.12
winget install -e --id Gyan.FFmpeg
```

> **Atenção:** prefira **Python 3.12** (evite 3.15+, onde `onnxruntime` pode ainda não possuir *wheels* pré-compiladas). Feche e abra um novo terminal após instalar e confirme:

```powershell
python --version
ffmpeg -version
```

### 2. Clonar e instalar dependências (Python + Remotion)

```powershell
git clone <URL_DO_SEU_REPOSITORIO>
cd <PASTA_DO_PROJETO>

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt

# Motor de Motion Graphics (Remotion — requer Node.js 20+)
cd remotion
npm install
npx remotion browser ensure
cd ..
```

> **PowerShell bloqueando `Activate.ps1`?** Libere scripts locais para o seu usuário com:
> `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`

> **Opcional (aceleração CUDA em GPU NVIDIA):** para rodar `faster-whisper` na GPU sem instalar o CUDA Toolkit completo:
> ```powershell
> pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
> ```

### 3. Configurar arquivos locais (não versionados no Git)

Copie os 3 arquivos de exemplo:

```powershell
Copy-Item .env.example .env
Copy-Item assets_sources.example.json assets_sources.json
Copy-Item brand_presets.example.json brand_presets.json
```

### 4. Obter as credenciais gratuitas

1. **Telegram (`TELEGRAM_BOT_TOKEN` e `ALLOWED_USER_ID`):**
   - Fale com **@BotFather** -> `/newbot` -> copie o token.
   - Fale com **@userinfobot** -> copie seu ID numérico.
2. **Gemini API (`GEMINI_API_KEY`):**
   - Crie uma chave gratuita em [Google AI Studio](https://aistudio.google.com/apikey).
3. **Google Drive OAuth 2.0 (`credentials.json`):**
   - Acesse o [Google Cloud Console](https://console.cloud.google.com/) e crie um projeto.
   - Em **APIs e Serviços -> Biblioteca**, ative a **Google Drive API**.
   - Em **Tela de permissão OAuth (Público-alvo)**, configure como **Externo** e adicione **seu próprio e-mail em Usuários de teste**.
   - Em **Credenciais -> Criar credenciais -> ID do cliente OAuth**, escolha **App para computador (Desktop app)**, baixe o JSON, renomeie para `credentials.json` e salve na raiz do projeto.

Preencha `.env` com suas chaves e, se quiser usar pastas existentes de SFX/overlays no Drive, adicione os links em `assets_sources.json`.

### 5. Validar o ambiente e rodar os testes

```powershell
python check_env.py
pytest -v tests/
```

### 6. Autenticar no Google Drive e sincronizar insumos

```powershell
python sync_assets.py
```

Na primeira execução, o navegador abrirá para autorizar sua conta Google e salvará `token.json` localmente.

> **Opcional — gerar um Brand Kit inicial gratuito:** se quiser gerar automaticamente telas de abertura retrô, doodles PNG, SFX 8-bit, loops Lo-Fi CC0 e fontes estáticas do Google Fonts e subir tudo em uma pasta do seu Drive:
> ```powershell
> python build_brand_kit.py --generate --download --upload
> ```

### 7. Rodar o bot

Modo normal:
```powershell
python bot.py
```

Modo **DEBUG** (exibe transcrição completa, prompt enviado ao Gemini, JSON retornado e comando FFmpeg exato):
```powershell
$env:LOG_LEVEL="DEBUG"; python bot.py
```

No Telegram, abra o bot e envie `/start`.

---

## Segurança e Privacidade

- `.env`, `credentials.json`, `token.json`, `assets_sources.json`, `brand_presets.json`, `assets/` e `temp/` estão listados no `.gitignore` e **nunca** devem ser commitados.
- Todos os comandos FFmpeg/FFprobe são executados via lista de argumentos (`create_subprocess_exec`, sem `shell=True`).
- O bot ignora silenciosamente mensagens e callbacks de qualquer usuário cujo ID seja diferente de `ALLOWED_USER_ID`.

---

## Roadmap (Próximas Evoluções)

- [x] **Edição em Etapas (*Staged Workflow*):** `/etapa` para editar em fases (`rough_cut`, `subtitles`, `pacing_audio`, `visual_polish`) preservando etapas já aprovadas (veja [`docs/architecture/system_design_v2.md`](docs/architecture/system_design_v2.md)).
- [x] **Exportação Pluggable (`exporters/`):** `/exportar` com `CleanBundleExporter` (MP4 limpo + `.srt` + stems), `CapCutLocalDraftExporter` (`draft_content.json` write-only para CapCut Desktop Windows) e `CapCutCloudExporter` (pacote `stdraft` para `external_mcp`).
- [x] **Web Studio em Tempo Real (`web_api.py` + `studio/`):** interface web responsiva para PC, tablet e celular na LAN (`STUDIO_HOST=0.0.0.0`, `STUDIO_ACCESS_TOKEN`) com `@remotion/player`, proxy 540p e edição clicando nas palavras da transcrição (`/studio`).
- [ ] **Thumbnail Studio local:** aba no Web Studio para escolher frame `±1`, headline e exportar PNG `9:16` / `3:4` / `1:1`.
- [ ] Fila de múltiplos vídeos enviados em lote.
- [ ] Suporte a Split Screen (2–3 faixas) nativo para Shorts 9:16.
- [ ] Cache inteligente e download sob demanda de insumos do Drive.
- [ ] Testes de integração end-to-end com vídeo sintético gerado via FFmpeg.

### Rodar o Web Studio (PC, Tablet ou Celular no Wi-Fi de casa)

```powershell
# 1. Compilar o frontend (uma vez)
npm --prefix apps/studio install
npm --prefix apps/studio run build

# 2. Subir o backend local do Studio (compartilha o mesmo SQLite com bot.py)
python web_api.py
```

Depois, envie `/studio` no Telegram para receber o link autenticado da rede local (`http://<IP_LAN>:8765/?project=...&token=...`).

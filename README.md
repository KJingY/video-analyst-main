# Video Analyst

A fully local, offline-capable AI desktop application for deep video analysis. Upload a video, chat with an AI assistant to transcribe audio, detect objects, extract on-screen text, find charts, and generate PDF/PowerPoint reports — all running offline using locally-hosted ML models.

---

## Features

| Capability | Implementation |
|---|---|
| **Audio Transcription** | Faster-Whisper (CPU, int8 quantised) |
| **Transcript Summary** | Extractive summarisation via sentence scoring |
| **Speaker Detection** | Heuristic turn segmentation from Whisper segments |
| **Object Detection** | YOLOv8n (COCO 80 classes) across sampled keyframes |
| **Scene Captioning** | BLIP (Salesforce/blip-image-captioning-base) |
| **OCR** | EasyOCR (English) on all keyframes |
| **Chart & Table Detection** | YOLO11 DocLayNet document-layout model + BLIP caption corroboration |
| **Report Generation** | PDF (ReportLab) and PowerPoint (python-pptx) |
| **Conversational Chat** | Natural-language queries over stored analysis results |
| **Analysis Caching** | Results persisted in SQLite; re-analysis only when explicitly forced |

---

## Running the App

The app has **two frontends that talk to the same Python backend**:

| Mode | Frontend | Transport to backend | When to use |
|---|---|---|---|
| **Tauri desktop** | Native WebView2 window | **gRPC** (`:50051`) via the Rust core | The real product experience |
| **Web browser** | Vite tab at `localhost:5173` | **HTTP / SSE** (`:8080`) | Fast UI iteration; environments where unsigned binaries are blocked |

The frontend auto-detects which mode it is in (`__TAURI_INTERNALS__`) and picks the transport — no code changes needed.

### One-command start (recommended)

From the repo root:

```powershell
.\scripts\dev.ps1            # backend + browser tab  (http://localhost:5173)
.\scripts\dev.ps1 -Tauri     # backend + native Tauri desktop window
```

This opens the backend and frontend in two separate windows. Close either window to stop it.

### Manual start

```powershell
# Terminal 1 — Python backend (gRPC :50051  +  HTTP :8080)
cd backend
.\.venv\Scripts\Activate.ps1
$env:HF_HUB_OFFLINE = "1"; $env:TRANSFORMERS_OFFLINE = "1"
python main.py

# Terminal 2 — frontend
cd frontend
npm run dev          # Tauri desktop window  (requires Rust toolchain on PATH)
#   …or…
npm run dev:web      # browser tab at http://localhost:5173
```

> **Note — `cargo` must be on PATH for `npm run dev`.** `tauri dev` shells out to `cargo`
> (installed by rustup to `~/.cargo/bin`). The `dev.ps1 -Tauri` script adds it automatically;
> if you run `npm run dev` by hand, ensure `cargo --version` works first.

### Production build

```powershell
cd frontend
npm run build        # bundles the React UI + Rust core + Python backend sidecar
```

In a release build the Tauri core spawns the packaged `video_analyst_backend.exe` automatically — the end user never starts the backend manually. (In dev you start Python yourself, as above.)

> **Corporate Application Control (WDAC / AppLocker):** locked-down environments may block
> the **unsigned** compiled `video-analyst.exe` with `os error 4551`. Code-sign the binary
> (and bundle installer) to clear the policy, or use **web mode** (`npm run dev:web`), which
> runs the identical UI in a browser tab with no native binary to block.

---

## Architecture Overview

```mermaid
graph TB
    subgraph Frontend ["Frontend (Tauri desktop / Web browser)"]
        UI["React 18 + Zustand\nTailwindCSS"]
        RELAY["Tauri Rust core\n(tonic gRPC client)"]
    end

    subgraph Backend ["Python Backend (single process)"]
        HTTP["aiohttp HTTP Server :8080\n(REST + SSE)"]
        GRPC["gRPC Server :50051\n(protobuf API)"]
        ORCH["Orchestrator Agent\n(intent routing)"]
        TX["Transcription Agent"]
        VIS["Vision Agent"]
        RPT["Report Agent"]
        PIPE["Analysis Pipeline\n(background asyncio task)"]

        subgraph MCP ["MCP Servers (in-process)"]
            MCP_VP["video_processing"]
            MCP_TX["transcription"]
            MCP_VIS["vision"]
            MCP_RPT["report"]
        end

        subgraph ML ["Local ML Models (CPU)"]
            WHISPER["Faster-Whisper tiny\n(~75 MB)"]
            YOLO["YOLOv8n\n(~6 MB)"]
            LAYOUT["YOLO11 DocLayout\n(~6 MB)"]
            BLIP["BLIP\n(~990 MB)"]
            OCR["EasyOCR\n(~100 MB)"]
        end

        DB[("SQLite\naiosqlite")]
    end

    UI -->|"Tauri invoke / listen"| RELAY
    RELAY -->|"gRPC\n127.0.0.1:50051"| GRPC
    UI -.->|"Web mode only:\nREST / SSE :8080"| HTTP
    GRPC --> ORCH
    HTTP --> ORCH
    ORCH --> TX & VIS & RPT & PIPE
    TX & VIS & RPT -->|"registry.call()"| MCP
    MCP_TX --> WHISPER
    MCP_VIS --> YOLO & LAYOUT & BLIP & OCR
    TX & VIS & RPT --> DB
    HTTP --> DB
```

---

## System Flow

### Chat message

```mermaid
sequenceDiagram
    participant U as User
    participant FE as React Frontend
    participant HTTP as aiohttp :8080
    participant ORCH as Orchestrator
    participant AGENT as Sub-Agent
    participant DB as SQLite

    U->>FE: Type message
    FE->>HTTP: POST /api/sessions/{sid}/messages
    HTTP->>ORCH: handle_message(content, video_id)
    ORCH->>ORCH: detect_intent() → Intent + confidence
    alt confidence < 0.40
        ORCH-->>HTTP: ClarificationEvent
        HTTP-->>FE: SSE: {type:"clarification", options:[...]}
        FE-->>U: Show option buttons
        U->>FE: Pick option
        FE->>HTTP: POST /api/sessions/{sid}/clarifications
        HTTP->>ORCH: handle_clarification(chosen_option)
    end
    ORCH->>AGENT: route to correct sub-agent
    AGENT->>DB: get_analysis_result() — check cache
    alt Cache hit
        DB-->>AGENT: Cached result
        AGENT-->>HTTP: ChunkEvent stream (no ML)
    else Cache miss
        AGENT->>AGENT: Run ML via MCP tools
        AGENT->>DB: upsert_analysis_result()
        AGENT-->>HTTP: ChunkEvent stream
    end
    HTTP-->>FE: SSE data: {...}\n\n
    FE-->>U: Streamed markdown response
    HTTP->>DB: Persist assistant message
```

### Background analysis pipeline

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant HTTP as HTTP Server
    participant PIPE as Analysis Pipeline
    participant MCP_VP as video_processing MCP
    participant MCP_TX as transcription MCP
    participant MCP_VIS as vision MCP
    participant DB as SQLite

    FE->>HTTP: POST /api/videos/{vid}/analysis
    HTTP->>PIPE: asyncio.create_task(run_pipeline)
    HTTP-->>FE: 202 {analysis_id}
    FE->>HTTP: GET /api/videos/{vid}/analysis/{aid}/progress (SSE poll)
    PIPE->>MCP_VP: probe_video → update DB metadata
    PIPE->>MCP_VP: extract_audio
    PIPE->>MCP_TX: transcribe_video → summarize_transcript → extract_speakers
    PIPE->>DB: upsert analysis_results ("transcription")
    PIPE->>MCP_VP: sample_keyframes (8 frames)
    loop Per keyframe
        PIPE->>MCP_VIS: detect_objects
        PIPE->>MCP_VIS: generate_captions
        PIPE->>MCP_VIS: extract_text_ocr
        PIPE->>MCP_VIS: detect_layout + detect_graphs
    end
    PIPE->>DB: upsert analysis_results ("vision")
    PIPE->>DB: update videos.analysis_status = "completed"
```

---

## Folder Structure

```
video-analyst/
├── backend/
│   ├── main.py                       # Entry point — starts gRPC + HTTP servers concurrently
│   ├── pyproject.toml                # Python deps grouped by feature phase
│   ├── models/
│   │   ├── yolov8n.pt               # Auto-downloadable weights (gitignored)
│   │   └── yolo11n_doc_layout.pt    # Custom DocLayNet weights (tracked)
│   ├── scripts/
│   │   ├── download_models.py       # Pre-downloads all model weights
│   │   └── smoke_test.py            # Quick end-to-end health check
│   └── src/
│       ├── agents/
│       │   ├── orchestrator.py      # Intent routing, clarification, contextual replies
│       │   ├── transcription_agent.py  # Whisper transcription + summarisation
│       │   ├── vision_agent.py      # Object / caption / OCR / graph detection
│       │   ├── report_agent.py      # PDF + PPTX report generation
│       │   ├── analysis_pipeline.py # 6-stage background pipeline
│       │   ├── intent.py            # Weighted keyword intent detection
│       │   ├── events.py            # Typed event dataclasses (SSE payload types)
│       │   └── base.py              # BaseAgent with tool-call helpers
│       ├── core/
│       │   ├── config.py            # Pydantic BaseSettings
│       │   ├── exceptions.py        # Domain exceptions
│       │   └── logger.py            # structlog setup
│       ├── database/
│       │   ├── connection.py        # aiosqlite connection + migration runner
│       │   ├── migrations/
│       │   │   └── 001_initial.sql  # Schema: 6 tables
│       │   └── repositories/
│       │       ├── video_repo.py    # Video + analysis result CRUD
│       │       ├── session_repo.py  # Chat session CRUD
│       │       ├── message_repo.py  # Chat message CRUD
│       │       └── report_repo.py   # Generated file metadata
│       ├── grpc_server/
│       │   ├── server.py            # gRPC server (port 50051)
│       │   └── handlers/            # chat, video, report gRPC handlers
│       ├── http_server/
│       │   └── server.py            # aiohttp REST + SSE server (port 8080)
│       ├── mcp_servers/
│       │   ├── registry.py          # MCPRegistry — routes tool calls in-process
│       │   ├── transcription/
│       │   │   ├── server.py        # FastMCP server definition
│       │   │   ├── inproc.py        # In-process adapter (no subprocess)
│       │   │   └── summarizer.py    # Extractive summariser
│       │   ├── vision/
│       │   │   ├── server.py        # FastMCP server definition
│       │   │   ├── inproc.py        # In-process adapter
│       │   │   └── graph_detector.py   # OpenCV chart-detection fallback
│       │   ├── video_processing/
│       │   │   ├── server.py        # probe, extract_audio, sample_keyframes
│       │   │   └── extractor.py     # FFmpeg / OpenCV helpers
│       │   └── report/
│       │       ├── server.py        # FastMCP server definition
│       │       ├── pdf_builder.py   # ReportLab PDF
│       │       └── pptx_builder.py  # python-pptx slides
│       └── models/
│           ├── model_manager.py     # Lazy-loading singleton for all ML models
│           └── openvino_loader.py   # Optional OpenVINO acceleration (stub)
├── frontend/
│   ├── src-tauri/                   # Tauri 2.x Rust core (replaces Electron)
│   │   ├── src/
│   │   │   ├── lib.rs               # App entry; builds tonic gRPC clients, manages state
│   │   │   └── commands.rs          # 15 #[tauri::command] gRPC relay handlers
│   │   ├── proto/                   # .proto copies compiled by build.rs (tonic-build)
│   │   ├── build.rs                 # Compiles protos with bundled protoc → Rust stubs
│   │   ├── Cargo.toml               # tonic, prost, tokio, tauri deps
│   │   └── tauri.conf.json          # Window + bundler + sidecar config
│   ├── src/
│   │   ├── App.tsx                  # Root component
│   │   ├── api/
│   │   │   └── client.ts            # Dual transport: Tauri invoke/gRPC OR HTTP/SSE
│   │   ├── components/
│   │   │   ├── ChatPanel.tsx        # Message list + input box
│   │   │   ├── InsightsPanel.tsx    # Analysis results viewer
│   │   │   ├── Sidebar.tsx          # Session list
│   │   │   ├── UploadDropzone.tsx   # Drag-and-drop upload
│   │   │   ├── PipelineStepper.tsx  # Animated analysis progress
│   │   │   ├── ClarificationDialog.tsx  # HITL option picker
│   │   │   ├── MessageBubble.tsx    # Markdown message with tool annotations
│   │   │   ├── ReportModal.tsx      # Report download UI
│   │   │   └── ...                  # VideoCard, Layout, Toaster, etc.
│   │   ├── store/
│   │   │   ├── chatStore.ts         # Messages + SSE streaming state
│   │   │   ├── sessionStore.ts      # Session list + active session
│   │   │   ├── videoStore.ts        # Video list + upload + analysis status
│   │   │   └── uiStore.ts           # Modal / panel visibility
│   │   └── types/
│   │       └── index.ts             # Shared TypeScript interfaces
│   └── vite.web.config.ts           # Vite dev server on :5173 (used by both web + Tauri)
├── shared/
│   └── proto/
│       ├── chat_service.proto
│       ├── video_service.proto
│       ├── report_service.proto
│       └── common.proto
├── scripts/
│   ├── dev.ps1                      # Start backend + frontend (Windows)
│   ├── generate_proto.ps1           # Regenerate Python gRPC stubs (Windows)
│   └── generate_proto.sh            # Regenerate Python gRPC stubs (Linux/macOS)
└── docs/
    ├── architecture.md
    ├── setup.md
    ├── development.md
    └── roadmap.md
```

---

## Backend Deep Dive

### Entry point (`backend/main.py`)

Starts two servers concurrently inside the same asyncio event loop:

- **gRPC server** on `:50051` — protobuf API; the Tauri desktop app's primary transport (via the Rust `tonic` relay)
- **HTTP server** on `:8080` — aiohttp REST + SSE; used by web-browser mode and for serving binary assets (frames, downloads)

Both servers share the same `Database` and `Settings` instances. The WebView cannot open a raw TCP gRPC socket itself, so in desktop mode the Tauri Rust core relays gRPC calls; in browser mode the UI falls back to the HTTP/SSE server.

### Intent detection (`src/agents/intent.py`)

Messages are classified by a weighted keyword scoring system. Each intent has `(keyword, weight)` pairs; scores are normalised to `[0, 1]` and compared against a `clarification_threshold` of `0.40`.

```
GREETING         → "hi" (2.0), "hello" (2.0), "thanks" (1.2), "hey" (0.9)
TRANSCRIBE       → "transcribe" (2.0), "transcript" (1.5), "audio" (0.8)
SUMMARIZE        → "summarize" (2.0), "summary" (1.5), "tldr" (1.5)
DETECT_OBJECTS   → "detect objects" (2.0), "object" (1.0), "identify" (0.9)
DESCRIBE_VISUAL  → "describe" (1.5), "visual" (1.2), "caption" (1.0)
OCR              → "ocr" (2.0), "on-screen text" (1.5), "text" (0.8)
DETECT_GRAPHS    → "chart" (1.5), "graph" (1.5), "plot" (1.0)
GENERATE_REPORT  → "report" (2.0), "pdf" (1.5), "powerpoint" (1.5)
FULL_ANALYSIS    → "full analysis" (2.0), "everything" (1.2)
CONTEXTUAL_QUERY → "what did you find" (1.5), "tell me about" (1.5), "who was" (1.2)
GENERAL_QUERY    → "help" (1.0), "can you" (0.7), "what can" (0.8)
```

Word-boundary matching (`\b`) prevents "hi" from scoring against "this" or "history". Short words (≤3 chars) use full `\bword\b` boundaries; longer words use left-boundary only (`\bword`) so "chart" also matches "charts".

### MCP Servers (`src/mcp_servers/`)

Four FastMCP servers run **in-process** — no subprocess or stdio serialisation overhead. `MCPRegistry` routes `await registry.call(server, tool, args)` directly to the in-process handler.

| Server | Tools | Models used |
|---|---|---|
| `video_processing` | `probe_video`, `extract_audio`, `sample_keyframes` | FFmpeg, OpenCV |
| `transcription` | `transcribe_video`, `summarize_transcript`, `extract_speakers` | Faster-Whisper |
| `vision` | `detect_objects`, `generate_captions`, `extract_text_ocr`, `detect_graphs`, `detect_layout` | YOLOv8n, BLIP, EasyOCR, YOLO11 |
| `report` | `generate_pdf_report`, `generate_pptx_report` | ReportLab, python-pptx |

### Analysis caching (`src/agents/`)

Every agent checks the DB at the top of `run()`:

```python
# TranscriptionAgent
cached = await self._videos.get_analysis_result(video_id, "transcription")
if cached and cached.result.get("text") is not None:
    yield self._thinking("Reading transcript from database…")
    response = _format_transcript_response(cached.result, intent)
    ...
    return   # no Whisper inference
```

`VisionAgent` additionally checks whether the specific analysis types for this intent (objects / captions / OCR / graphs) are already in the cache. If a previous run covered only some types, it runs only the missing ones and **merges** into the existing vision record rather than overwriting.

---

## Frontend Deep Dive

A **React 18 + TypeScript** app styled with **TailwindCSS**. State is managed by four **Zustand** stores.

### Running modes

| Command | Description |
|---|---|
| `npm run dev` | Tauri desktop window with HMR — communicates via **gRPC** through the Rust core |
| `npm run dev:web` | Browser mode via Vite at `localhost:5173` — communicates via **HTTP/SSE** |
| `npm run build` | Production Tauri build (bundles UI + Rust core + Python sidecar) |

### API client (`src/api/client.ts`) — dual transport

The client auto-detects its environment and selects a transport. Both return identical TypeScript types, so store/component code is transport-agnostic.

```
IS_TAURI = '__TAURI_INTERNALS__' in window

  Tauri window →  invoke() / listen()  →  Rust (tonic)  →  gRPC  :50051
  Web browser  →  fetch / SSE          →  HTTP                   :8080
```

- **Unary calls** (sessions/videos CRUD): `invoke('grpc_*')` in Tauri; `fetch` JSON in web.
- **Streaming** (chat messages, clarifications, analysis progress): in Tauri, a Rust command starts the gRPC server-stream and re-emits each item as a Tauri event; a `tauriStream<T>()` async-generator helper bridges those events back into the same `AsyncGenerator` shape the stores already consume from SSE. A `{ "__stream_end__": true }` sentinel marks end-of-stream.
- **Still HTTP in both modes**: analysis results, keyframe image URLs (`<img src>`), and file downloads — these need to be resolvable as plain URLs in the WebView.

### Zustand stores

| Store | Responsibilities |
|---|---|
| `videoStore` | Video list, upload state, analysis status polling |
| `sessionStore` | Chat session list, active session, title updates |
| `chatStore` | Message list, SSE streaming state, clarification handling |
| `uiStore` | Modal visibility, panel states, toast notifications |

### Key components

| Component | Purpose |
|---|---|
| `ChatPanel` | Message history + input; streams agent responses as they arrive |
| `InsightsPanel` | Tabs for objects, OCR text, charts, captions from analysis results |
| `PipelineStepper` | Animated 6-stage progress display during background analysis |
| `ClarificationDialog` | Modal with option buttons when AI confidence is below threshold |
| `UploadDropzone` | Drag-and-drop area; calls `POST /api/videos/upload` |
| `ReportModal` | Lists generated PDF/PPTX files with download links |
| `MessageBubble` | Renders markdown via `react-markdown` + `remark-gfm`; annotates thinking/tool steps |

---

## Database Design

SQLite at `backend/data/video_analyst.db`. Schema in `backend/src/database/migrations/001_initial.sql`.

### `videos`

| Column | Type | Notes |
|---|---|---|
| `id` | TEXT PK | UUID |
| `filename` | TEXT | Original filename |
| `absolute_path` | TEXT | Local path to uploaded file |
| `file_size_bytes` | INTEGER | |
| `duration_seconds` | REAL | Populated after FFmpeg probe |
| `width`, `height` | INTEGER | |
| `fps` | REAL | |
| `codec` | TEXT | |
| `mime_type` | TEXT | |
| `analysis_status` | TEXT | `pending` / `in_progress` / `completed` / `failed` |
| `uploaded_at` | TEXT | ISO-8601 |
| `analyzed_at` | TEXT | |

### `sessions`

| Column | Type | Notes |
|---|---|---|
| `id` | TEXT PK | UUID |
| `title` | TEXT | |
| `video_id` | TEXT FK → videos | |
| `message_count` | INTEGER | |
| `created_at`, `updated_at` | TEXT | |

### `messages`

| Column | Type | Notes |
|---|---|---|
| `id` | TEXT PK | UUID |
| `session_id` | TEXT FK → sessions | |
| `role` | TEXT | `user` / `assistant` |
| `content` | TEXT | Full message text |
| `tools_called` | TEXT | JSON array of tool names |
| `confidence` | REAL | Intent confidence score |
| `was_clarification` | INTEGER | Boolean flag |
| `created_at` | TEXT | |

### `analysis_results`

| Column | Type | Notes |
|---|---|---|
| `id` | TEXT PK | UUID |
| `video_id` | TEXT FK → videos | |
| `analysis_type` | TEXT | `transcription` / `vision` |
| `result` | TEXT | JSON blob of all analysis data |
| `created_at`, `updated_at` | TEXT | |

Unique constraint on `(video_id, analysis_type)`. `upsert_analysis_result()` uses `INSERT OR REPLACE` so partial re-runs merge cleanly.

**`transcription` result shape:**
```json
{
  "text": "Full transcript...",
  "segments": [{"start": 0.0, "end": 2.5, "text": "..."}],
  "summary": "5-sentence extractive summary...",
  "speaker_turns": [{"speaker": "Speaker A", "start": 0.0, "end": 2.5, "text": "..."}],
  "language": "en",
  "language_probability": 0.99,
  "duration_s": 120.0
}
```

**`vision` result shape:**
```json
{
  "frames_analyzed": 8,
  "frames": [{"name": "frame_000.jpg", "timestamp_s": 0.0}],
  "detected_objects": [{"label": "person", "confidence": 0.85, "timestamp_s": 0.0}],
  "frame_captions": [{"caption": "a man presenting slides", "timestamp_s": 0.0}],
  "ocr_text_blocks": [{"text": "Q3 Revenue", "confidence": 0.92, "timestamp_s": 15.0}],
  "graph_detections": [{"chart_type": "bar", "confidence": 0.88, "timestamp_s": 30.0}]
}
```

### `generated_files`

Metadata for produced reports: `id`, `video_id`, `session_id`, `file_type`, `filename`, `absolute_path`, `file_size_bytes`, `title`, `created_at`. Files served via `GET /api/files/{fid}`.

### `message_files`

Junction table linking messages to generated files: `message_id`, `file_id`.

---

## Agent Architecture

### Event stream (`src/agents/events.py`)

All agents are async generators yielding typed event objects. The HTTP server serialises them to JSON SSE lines (`data: {...}\n\n`).

| Event class | SSE `type` | Key fields |
|---|---|---|
| `ThinkingEvent` | `thinking` | `agent`, `thought`, `confidence` |
| `ToolCallStartEvent` | `tool_start` | `tool`, `server` |
| `ToolCallCompleteEvent` | `tool_done` | `tool`, `server`, `summary` |
| `ToolCallFailedEvent` | `tool_fail` | `tool`, `error` |
| `ChunkEvent` | `chunk` | `chunk` (text fragment) |
| `ClarificationEvent` | `clarification` | `clarification_id`, `question`, `options`, `confidence` |
| `CompleteEvent` | `complete` | `content`, `confidence`, `agent`, `tools`, `files` |
| `ErrorEvent` | `error` | `message`, `code` |

### Orchestrator routing logic

```
user message
    │
    ▼ detect_intent(message) → Intent + confidence
    │
    ├─ confidence < 0.40 ──→ ClarificationEvent (HITL; user picks option)
    │
    ├─ GREETING             → _greeting_response()    (DB read only, no ML)
    ├─ CONTEXTUAL_QUERY     → _contextual_response()  (DB read only, no ML)
    ├─ GENERAL_QUERY        → _contextual_response()  (DB read only, no ML)
    │
    ├─ TRANSCRIBE / SUMMARIZE                         → TranscriptionAgent
    ├─ DETECT_OBJECTS / DESCRIBE_VISUAL
    │  OCR / DETECT_GRAPHS                            → VisionAgent
    ├─ GENERATE_REPORT                                → ReportAgent
    └─ FULL_ANALYSIS       → TranscriptionAgent → VisionAgent (sequential)
```

`GREETING` and `CONTEXTUAL_QUERY` read cached analysis results from the DB and synthesise natural-language answers without calling any ML model. This is how "hi" gets a context-aware greeting ("Hey! I'm working with **lecture.mp4**. I've already run transcription and visual analysis...") and "who was speaking?" returns speaker names without re-running Whisper.

---

## Local AI Models

| Model | Disk size | Task | Loaded by |
|---|---|---|---|
| Faster-Whisper `tiny` | ~75 MB | Audio-to-text transcription (CPU int8) | `transcription` MCP |
| YOLOv8n | ~6 MB | Object detection (COCO 80 classes) | `vision` MCP |
| YOLO11n DocLayNet | ~6 MB | Document layout regions (Picture, Table) | `vision` MCP |
| BLIP (blip-image-captioning-base) | ~990 MB | Scene captioning | `vision` MCP |
| EasyOCR (English) | ~100 MB | On-screen text extraction | `vision` MCP |

All models are loaded lazily on first use by `ModelManager` (`src/models/model_manager.py`) and held in memory. Each model is protected by an `asyncio.Lock` so concurrent requests do not trigger double-loads.

**Chart detection pipeline** (per keyframe):

1. YOLO11 DocLayNet classifies regions into `Table`, `Picture`, or other layout elements.
2. BLIP generates a scene caption; `_caption_chart_type()` infers a chart subtype ("bar", "pie", "line", "table") from the caption text.
3. A `Table` region is recorded directly. A `Picture` region becomes a chart detection only when the BLIP caption confirms it — preventing false positives on photographs.
4. If YOLO11 weights are absent, an OpenCV heuristic (`graph_detector.py`) is used as fallback, gated by the BLIP caption.

---

## gRPC Communication

Protocol buffers in `shared/proto/`:

| File | Services defined |
|---|---|
| `chat_service.proto` | `SendMessage` (server-streaming), `RespondToClarification` |
| `video_service.proto` | `RegisterVideo`, `StartAnalysis`, `WatchAnalysisProgress`, `ListVideos`, `DeleteVideo` |
| `report_service.proto` | `GenerateReport`, `DownloadFile` |
| `common.proto` | Shared message types (AgentEvent, VideoRecord, etc.) |

Python stubs are generated into `backend/generated/` via:

```powershell
.\scripts\generate_proto.ps1
```

The gRPC server runs on `:50051` from `src/grpc_server/server.py`.

**The Tauri desktop app uses gRPC as its primary transport.** Browser WebViews still cannot open raw TCP gRPC sockets, so the calls are relayed through Tauri's Rust core:

```
React (WebView)  →  invoke('grpc_list_videos')      [Tauri IPC]
Rust core        →  VideoServiceClient (tonic)       [gRPC over HTTP/2]
Python backend   →  VideoService.ListVideos          [:50051]
```

The Rust side (`frontend/src-tauri/`) compiles the same `.proto` files with `tonic-build` (using a bundled `protoc`, no system install needed) and exposes one `#[tauri::command]` per RPC. Server-streaming RPCs are re-emitted to the WebView as Tauri events. The HTTP/SSE server remains for **web-browser mode** and for serving binary assets (frames, report downloads).

---

## Report Generation

When the user asks to generate a report, `ReportAgent` calls two MCP tools:

1. `report.generate_pdf_report` → `pdf_builder.py` (ReportLab)
2. `report.generate_pptx_report` → `pptx_builder.py` (python-pptx)

Both builders read `analysis_results` for the target video and include:

- Video metadata (filename, duration, resolution)
- Executive summary from Whisper summarisation
- Speaker turn table
- Full transcript (paginated)
- Top detected objects with occurrence counts
- On-screen text (OCR blocks)
- Chart/graph detections with confidence scores and timestamps

Generated files are saved to `backend/output/{video_id}/` and registered in `generated_files`. The frontend downloads them via `GET /api/files/{fid}` which streams the file with the correct `Content-Disposition` header.

---

## Caching Strategy

Expensive ML inference runs **at most once per video**:

1. **Background pipeline** (`POST /api/videos/{vid}/analysis`) runs all 6 stages and persists results to `analysis_results`.
2. **Per-chat agents** always check the DB cache at the start of `run()`. Cache hit → format and stream immediately; no ML runs.
3. **Partial vision merge**: asking "detect objects" then later "extract text" runs only the missing types and merges into the existing vision record.
4. **Force re-run**: `POST /api/videos/{vid}/analysis` with `{"force_rerun": true}` bypasses the `analysis_status == "completed"` guard and re-runs the full pipeline.

---

## Example User Workflows

### Workflow 1: Transcribe a meeting recording

```
User  → uploads meeting-recording.mp4
User  → "transcribe the video"
         TranscriptionAgent: extracts audio → Whisper → saves to DB
         Response: full transcript + speaker turns

User  → "summarise it"
         TranscriptionAgent: reads from DB cache (no Whisper re-run)
         Response: 5-sentence extractive summary
```

### Workflow 2: Full analysis and report

```
User  → uploads lecture-slides.mp4
User  → "analyse everything"
         TranscriptionAgent + VisionAgent run sequentially
         All results saved to DB

User  → "what charts did you find?"
         Orchestrator: CONTEXTUAL_QUERY intent
         Reads graph_detections from DB (no ML)
         Response: "Found 3 charts: Bar chart at t=30s, Pie chart at t=45s..."

User  → "generate a report"
         ReportAgent: produces lecture-slides_report.pdf and .pptx
         Download links appear in the ReportModal
```

### Workflow 3: Conversational with context

```
User  → "hi"
         GREETING intent (confidence 1.0)
         Response: "Hey! I'm working with lecture-slides.mp4.
                    I've already run transcription and visual analysis on it..."

User  → "who was speaking?"
         CONTEXTUAL_QUERY intent
         Reads speaker_turns from DB
         Response: "2 speakers detected: Speaker A, Speaker B"
```

---

## Setup Instructions

### Prerequisites

- Python 3.11+
- Node.js 20+
- **Rust toolchain** (for the Tauri desktop build) — install via [rustup](https://rustup.rs); ensure `cargo --version` works. Not needed for `npm run dev:web`.
- **WebView2 runtime** (Windows) — preinstalled on Windows 11; the Tauri window needs it.
- FFmpeg on PATH — `winget install FFmpeg` (Windows) / `brew install ffmpeg` (macOS)
- (Optional) Git LFS — for `yolo11n_doc_layout.pt` if cloning fresh

### 1. Clone the repository

```bash
git clone <repo-url>
cd video-analyst
```

### 2. Backend setup

```bash
cd backend
python -m venv .venv

# Activate
.\.venv\Scripts\Activate.ps1        # Windows PowerShell
source .venv/bin/activate            # Linux / macOS

# Install dependencies
pip install -e ".[phase3-core,phase3-vision]"

# Behind a corporate SSL-inspection proxy — add trusted hosts:
pip install --trusted-host pypi.org --trusted-host files.pythonhosted.org \
    -e ".[phase3-core,phase3-vision]"

# Pre-download ML model weights
python scripts/download_models.py

# Start backend (binds :50051 gRPC + :8080 HTTP)
python main.py
```

### 3. Frontend setup

```bash
cd frontend
npm install

npm run dev          # Tauri desktop window (needs Rust + cargo on PATH)
#   …or…
npm run dev:web      # browser tab at http://localhost:5173
```

### 4. One-command dev start (Windows)

```powershell
.\scripts\dev.ps1            # backend + browser tab   (http://localhost:5173)
.\scripts\dev.ps1 -Tauri     # backend + Tauri desktop window
```

### Environment variables (`backend/.env`)

`config.py` reads `.env` **relative to the current working directory**, so the file must live in
`backend/.env` (not the repo root). List-typed settings must be valid **JSON**, not comma-separated —
a bare comma list raises `SettingsError: error parsing value for field "allowed_mime_types"`.

```env
# gRPC + storage
GRPC_HOST=127.0.0.1
GRPC_PORT=50051
DB_PATH=~/.local/share/video-analyst/data.db
UPLOAD_DIR=~/.local/share/video-analyst/uploads
OUTPUT_DIR=~/.local/share/video-analyst/output

# Skip HuggingFace Hub update-check network calls (required behind SSL proxies;
# leaving this at 0 causes a ~600 s hang on first model load)
HF_HUB_OFFLINE=1

# Routing confidence below this triggers a clarification request
CLARIFICATION_THRESHOLD=0.65

# Upload limits — note JSON array syntax (NOT a comma list)
MAX_UPLOAD_SIZE_MB=500
ALLOWED_MIME_TYPES=["video/mp4","video/quicktime","video/x-msvideo"]
```

### Troubleshooting: port conflicts

If the backend fails to bind because a stale Python or `video-analyst` process is holding a port:

```powershell
Get-Process python,video-analyst -ErrorAction SilentlyContinue | Stop-Process -Force
# or target the specific port:
Get-NetTCPConnection -LocalPort 50051,8080,5173 -State Listen |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
```

---

## Known Limitations

- **CPU-only inference**: No GPU support by default. Whisper `tiny` takes ~2× real-time; BLIP ~1–2 s per frame on a typical laptop.
- **English-only OCR**: EasyOCR is configured for English only.
- **Heuristic speaker diarisation**: True speaker identification requires a model like pyannote.audio. The current implementation infers turns from pause/gap boundaries in Whisper segments.
- **No authentication**: Single-user local desktop application — no auth layer.
- **Unsigned Tauri binary blocked by Application Control**: In locked-down corporate environments, Windows Defender Application Control (WDAC) may refuse to execute the unsigned `video-analyst.exe` (`os error 4551`). Code-sign the binary, or run `npm run dev:web` — the identical UI in a browser tab with no native binary to block.

---

## Future Improvements

- **GPU / OpenVINO acceleration**: `src/models/openvino_loader.py` stub is already in place; wire it into `ModelManager`.
- **True speaker diarisation** with pyannote.audio for named speaker attribution.
- **Multi-language support**: Whisper supports 99 languages; expose a `language` parameter in the UI.
- **Timeline visualisation**: Plot detected objects, text, and charts against the video timeline.
- **Vector search over transcripts**: Embed segments and enable semantic question-answering.
- **Code-signed release**: Sign the Tauri binary + installer with a trusted certificate so it clears WDAC/AppLocker Application Control on locked-down machines.

---

## Technical Decisions

### Why both gRPC and HTTP/SSE?

The product is a Tauri desktop app, and its primary transport is **gRPC** — but a WebView still cannot open a raw TCP gRPC socket directly. The Tauri Rust core bridges that gap: the React UI calls `invoke()`, the Rust `tonic` client makes the real gRPC call, and server-streams are re-emitted as Tauri events. This keeps the strongly-typed protobuf contract end-to-end without a gRPC-web proxy.

The **HTTP/SSE** server is retained for two reasons: (1) **web-browser mode** (`npm run dev:web`), where there is no Rust core to relay through — invaluable when the native binary is blocked by Application Control; and (2) serving **binary assets** (keyframe images, report downloads) that must resolve as plain URLs inside the WebView. Both servers run in the same asyncio loop from `main.py` and share one DB connection — no duplicated business logic.

### Why in-process MCP servers?

This is a single-process desktop app. Launching stdio subprocesses per MCP server would add ~200 ms startup latency per tool call, require extra serialisation buffers, and complicate Windows process management. The `inproc.py` adapters call the FastMCP tool functions directly — same Python objects, zero overhead — while the FastMCP server definitions remain intact and independently testable.

### Why SQLite?

Single-user desktop app with no concurrent writers. SQLite + aiosqlite provides ACID transactions, a stable schema, and zero operational overhead. Analysis results are stored as JSON blobs in the `result` column rather than fully normalised tables, avoiding premature schema complexity.

### Why Faster-Whisper over openai-whisper?

Faster-Whisper uses CTranslate2 with int8 quantisation on CPU. This reduces the `tiny` model from ~300 MB to ~75 MB and speeds up inference by 2–4× compared to the original PyTorch implementation — significant for a laptop-first, offline-first application.

### Why BLIP over Florence-2?

Florence-2 (Microsoft) requires ~1.4 GB and a specific PyTorch 2.x build. BLIP (Salesforce, ~990 MB) is lighter, has mature HuggingFace ecosystem support, runs on CPU without custom build flags, and is accurate enough for the chart-type disambiguation task it performs alongside the YOLO11 layout detector.

---

## Challenges Encountered

### Corporate SSL proxy hanging HuggingFace requests

The corporate environment runs SSL inspection. HuggingFace Hub's default model update check tried to reach `huggingface.co`, which hung for ~600 seconds before timing out. Fixed by loading `WhisperModel` with `local_files_only=True` on first attempt, falling back to a network download only when no cached model is found. `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` in `.env` suppress similar checks in `transformers`.

### Intent detection false-positives with word boundaries

Plain substring matching caused "hi" to score against "this" and "history". Fixed by using `re.search(r"\bword\b")` for words ≤3 characters and `re.search(r"\bword")` (left-boundary only) for longer words, so "chart" matches "charts" but not "archetype". Keyword weights for ambiguous words like "hey" were tuned down (0.9) so "hey, can you transcribe?" correctly routes to `TRANSCRIBE` rather than `GREETING`.

### Analysis re-running on every chat message

The original design re-ran Whisper and YOLO on every message. Fixed by checking `get_analysis_result(video_id, type)` at the top of each agent's `run()`. On a cache hit, results are formatted from the JSON blob and streamed back within milliseconds — no ML inference runs.

### Unsigned binary blocked by Application Control (Electron → Tauri)

The original `electron.exe` was flagged as an unsigned executable by corporate AppLocker/WDAC policy. The app was migrated to **Tauri 2.x** for a far smaller, dependency-free binary — but the unsigned Tauri `video-analyst.exe` can *also* be blocked by Windows Defender Application Control (`os error 4551`) on enforced machines. Two mitigations ship: (1) the `dev:web` script runs the identical React UI via Vite in a browser tab with no native binary at all; (2) the production binary/installer can be code-signed to clear the policy.

### gRPC from a WebView (the Tauri Rust relay)

A WebView cannot make raw gRPC calls, and the React UI still needed the typed protobuf API. Solved with a relay in the Tauri Rust core: each RPC is wrapped in a `#[tauri::command]` that uses a `tonic` client against `:50051`; server-streaming RPCs are re-emitted to JS as Tauri events and reassembled by a `tauriStream()` async-generator. Two build-time snags were worked through: the generated stub module hierarchy had to mirror the proto package exactly (`videoanalyst::video::v1`) so cross-package `super::super::common` paths resolve, and the lazy `tonic` channel must be constructed inside a Tokio runtime context (`tauri::async_runtime::block_on`) or it panics with "there is no reactor running".

---

## Assessment Requirements Mapping

| Requirement | Implementation |
|---|---|
| Local AI inference — no cloud APIs | Faster-Whisper, YOLOv8n, BLIP, EasyOCR, YOLO11 in `src/models/` |
| Multi-agent architecture | `Orchestrator` → `TranscriptionAgent` / `VisionAgent` / `ReportAgent` |
| MCP tool use | 4 FastMCP servers, 13 tools, called via `MCPRegistry` |
| Streaming responses | SSE `ChunkEvent` stream from agent to frontend |
| Persistent chat history | `sessions` + `messages` tables in SQLite |
| Background video pipeline | `analysis_pipeline.py` — 6 stages, progress via SSE |
| Report generation | PDF (`pdf_builder.py`) + PPTX (`pptx_builder.py`) |
| Intent detection + HITL clarification | `intent.py` + `ClarificationEvent` + `ClarificationDialog` |
| Analysis caching / idempotency | `analysis_results` table with upsert merge in all agents |
| Desktop app | Tauri 2.x (Rust core + WebView2); browser fallback via `dev:web` |
| Relational database | SQLite, 6-table schema, aiosqlite async driver |
| API contract | Protobuf definitions; Python gRPC server + Rust `tonic` client, used live by the desktop app |

---

## Conclusion

Video Analyst is a fully local, offline-capable video intelligence desktop application. It combines a multi-agent Python backend (Orchestrator, Transcription, Vision, Report agents), four in-process MCP tool servers, and a React/Zustand frontend to deliver an end-to-end pipeline: upload a video → analyse it once → ask questions about it in natural language → export a report.

All ML inference (Whisper, YOLO, BLIP, EasyOCR) runs on-device with no cloud dependencies. Results are cached in SQLite so subsequent queries are instant. The architecture is modular — each agent and MCP server is independently testable and can be extended without touching the others.

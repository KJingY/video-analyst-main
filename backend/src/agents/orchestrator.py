"""Orchestrator Agent.

Receives user messages, detects intent, and routes to the correct sub-agent.
When confidence < threshold it emits a ClarificationRequestEvent and pauses.
The gRPC handler resumes routing on RespondToClarification.

All state between SendMessage and RespondToClarification is held in-memory in
``_pending`` (keyed by clarification_id) — safe because this is a single
process desktop app.
"""
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

import structlog

from src.agents.events import (
    AgentEvent,
    AgentKind,
    ClarificationEvent,
    CompleteEvent,
    ErrorEvent,
    ThinkingEvent,
)
from src.agents.intent import (
    Intent,
    IntentResult,
    clarification_options,
    detect_intent,
    intent_from_option,
)

if TYPE_CHECKING:
    from src.core.config import Settings
    from src.database.repositories.video_repo import VideoRepository
    from src.mcp_servers.registry import MCPRegistry

log = structlog.get_logger(__name__)


class Orchestrator:
    """Routes chat messages to the appropriate sub-agent.

    Not a BaseAgent subclass because it orchestrates rather than doing
    direct MCP tool work itself.
    """

    def __init__(
        self,
        registry: "MCPRegistry",
        settings: "Settings",
        videos: "VideoRepository",
    ) -> None:
        self._registry = registry
        self._settings = settings
        self._videos = videos
        # clarification_id -> {video_id, original_message, intent_result}
        self._pending: dict[str, dict[str, Any]] = {}

    # ── Main entry: SendMessage ────────────────────────────────────────────────

    async def handle_message(
        self,
        message: str,
        video_id: str | None = None,
    ) -> AsyncIterator[AgentEvent]:
        """Process a user chat message.

        Yields AgentEvent objects.  The stream ends with either a
        CompleteEvent or a ClarificationEvent (if HITL is needed).
        """
        intent_result = detect_intent(message)
        log.info(
            "intent_detected",
            intent=intent_result.intent,
            confidence=intent_result.confidence,
        )

        yield ThinkingEvent(
            agent=AgentKind.ORCHESTRATOR,
            thought=(
                f"Intent: {intent_result.intent.value} "
                f"(confidence {intent_result.confidence:.0%})"
            ),
            confidence=intent_result.confidence,
        )

        # ── HITL: confidence below threshold ─────────────────────────────────
        if intent_result.confidence < self._settings.clarification_threshold:
            clarification_id = str(uuid.uuid4())
            self._pending[clarification_id] = {
                "video_id": video_id,
                "original_message": message,
                "intent_result": intent_result,
            }
            yield ClarificationEvent(
                clarification_id=clarification_id,
                question=(
                    "I'm not sure what you'd like me to do with this video. "
                    "Which of these best describes your request?"
                ),
                options=clarification_options(intent_result),
                confidence=intent_result.confidence,
            )
            return

        # ── Route to sub-agent ────────────────────────────────────────────────
        async for event in self._route(intent_result, video_id, message):
            yield event

    # ── Clarification response: RespondToClarification ────────────────────────

    async def handle_clarification(
        self,
        clarification_id: str,
        chosen_option: str,
        free_text: str = "",
        video_id: str | None = None,
    ) -> AsyncIterator[AgentEvent]:
        """Re-route using the user's chosen clarification option."""
        pending = self._pending.pop(clarification_id, None)

        if free_text.strip():
            intent_result = detect_intent(free_text)
        elif chosen_option:
            intent = intent_from_option(chosen_option)
            intent_result = IntentResult(intent=intent, confidence=1.0)
        elif pending:
            intent_result = pending["intent_result"]
            intent_result = IntentResult(intent=intent_result.intent, confidence=0.80)
        else:
            intent_result = IntentResult(intent=Intent.FULL_ANALYSIS, confidence=0.80)

        resolved_video_id = video_id or (pending or {}).get("video_id")

        yield ThinkingEvent(
            agent=AgentKind.ORCHESTRATOR,
            thought=f"Clarified intent: {intent_result.intent.value} — routing now…",
            confidence=intent_result.confidence,
        )

        async for event in self._route(intent_result, resolved_video_id, chosen_option or free_text):
            yield event

    # ── Routing logic ─────────────────────────────────────────────────────────

    async def _route(
        self,
        result: IntentResult,
        video_id: str | None,
        message: str,
    ) -> AsyncIterator[AgentEvent]:
        intent = result.intent

        # Conversational intents handle missing video themselves
        conversational = {Intent.GREETING, Intent.CONTEXTUAL_QUERY, Intent.GENERAL_QUERY}

        if intent not in conversational and not video_id:
            yield CompleteEvent(
                full_content=(
                    "Please upload or select a video first before asking me to "
                    + {
                        Intent.TRANSCRIBE:      "transcribe it.",
                        Intent.SUMMARIZE:       "summarise it.",
                        Intent.DETECT_OBJECTS:  "detect objects in it.",
                        Intent.DESCRIBE_VISUAL: "describe it visually.",
                        Intent.OCR:             "extract its on-screen text.",
                        Intent.DETECT_GRAPHS:   "detect its charts.",
                        Intent.GENERATE_REPORT: "generate a report.",
                        Intent.FULL_ANALYSIS:   "analyse it.",
                    }.get(intent, "process it.")
                ),
                confidence=1.0,
                agent_kind=AgentKind.ORCHESTRATOR,
            )
            return

        if intent == Intent.GREETING:
            async for ev in self._greeting_response(message, video_id):
                yield ev
            return

        if intent in (Intent.CONTEXTUAL_QUERY, Intent.GENERAL_QUERY):
            async for ev in self._contextual_response(message, video_id):
                yield ev
            return

        if intent in (Intent.TRANSCRIBE, Intent.SUMMARIZE):
            async for ev in self._run_transcription(video_id, intent):  # type: ignore[arg-type]
                yield ev
            return

        if intent in (Intent.DETECT_OBJECTS, Intent.DESCRIBE_VISUAL, Intent.OCR, Intent.DETECT_GRAPHS):
            async for ev in self._run_vision(video_id, intent):  # type: ignore[arg-type]
                yield ev
            return

        if intent == Intent.GENERATE_REPORT:
            async for ev in self._run_report(video_id):  # type: ignore[arg-type]
                yield ev
            return

        if intent == Intent.FULL_ANALYSIS:
            async for ev in self._run_full(video_id):  # type: ignore[arg-type]
                yield ev
            return

        yield ErrorEvent(message=f"Unhandled intent: {intent}", code="UNIMPLEMENTED")

    # ── Sub-agent launchers ────────────────────────────────────────────────────

    async def _get_video_path(self, video_id: str) -> str | None:
        try:
            rec = await self._videos.get(video_id)
            return rec.absolute_path
        except Exception:
            return None

    async def _run_transcription(
        self, video_id: str, intent: Intent
    ) -> AsyncIterator[AgentEvent]:
        from src.agents.transcription_agent import TranscriptionAgent

        vpath = await self._get_video_path(video_id)
        if not vpath:
            yield ErrorEvent(message=f"Video {video_id} not found in database.")
            return

        agent = TranscriptionAgent(self._registry, self._settings, self._videos)
        async for ev in agent.run(
            video_id=video_id,
            video_path=vpath,
            intent=intent.value,
        ):
            yield ev

    async def _run_vision(
        self, video_id: str, intent: Intent
    ) -> AsyncIterator[AgentEvent]:
        from src.agents.vision_agent import VisionAgent

        vpath = await self._get_video_path(video_id)
        if not vpath:
            yield ErrorEvent(message=f"Video {video_id} not found in database.")
            return

        agent = VisionAgent(self._registry, self._settings, self._videos)
        async for ev in agent.run(
            video_id=video_id,
            video_path=vpath,
            intent=intent.value,
        ):
            yield ev

    async def _run_report(self, video_id: str) -> AsyncIterator[AgentEvent]:
        from src.agents.report_agent import ReportAgent

        vpath = await self._get_video_path(video_id)
        if not vpath:
            yield ErrorEvent(message=f"Video {video_id} not found in database.")
            return

        agent = ReportAgent(self._registry, self._settings, self._videos)
        async for ev in agent.run(
            video_id=video_id,
            video_path=vpath,
            formats=["pdf", "pptx"],
        ):
            yield ev

    async def _run_full(self, video_id: str) -> AsyncIterator[AgentEvent]:
        """Run transcription → vision → (report kept as a separate ask)."""
        from src.agents.transcription_agent import TranscriptionAgent
        from src.agents.vision_agent import VisionAgent

        vpath = await self._get_video_path(video_id)
        if not vpath:
            yield ErrorEvent(message=f"Video {video_id} not found in database.")
            return

        tx_agent = TranscriptionAgent(self._registry, self._settings, self._videos)
        async for ev in tx_agent.run(
            video_id=video_id,
            video_path=vpath,
            intent="full_analysis",
        ):
            yield ev

        vis_agent = VisionAgent(self._registry, self._settings, self._videos)
        async for ev in vis_agent.run(
            video_id=video_id,
            video_path=vpath,
            intent="full_analysis",
        ):
            yield ev

        yield CompleteEvent(
            full_content=(
                "Full analysis complete. Transcription and visual analysis results are saved.\n"
                "Ask me to 'generate a report' to export them as PDF or PPTX."
            ),
            confidence=0.95,
            agent_kind=AgentKind.ORCHESTRATOR,
        )

    # ── Conversational handlers ────────────────────────────────────────────────

    async def _greeting_response(
        self, message: str, video_id: str | None
    ) -> AsyncIterator[AgentEvent]:
        """Friendly response to greetings — contextualised to the current video."""
        if not video_id:
            yield CompleteEvent(
                full_content=(
                    "Hey! I'm your video analysis assistant.\n\n"
                    "Upload a video and I can:\n\n"
                    "- **Transcribe** the audio to text\n"
                    "- **Summarise** what was said\n"
                    "- **Detect** objects, people, and visual elements\n"
                    "- **Extract** text shown on screen (OCR)\n"
                    "- **Find** charts and graphs\n"
                    "- **Generate** PDF or PowerPoint reports\n\n"
                    "What would you like to do?"
                ),
                confidence=1.0,
                agent_kind=AgentKind.ORCHESTRATOR,
            )
            return

        try:
            video_rec = await self._videos.get(video_id)
            analysis = await self._videos.get_all_analysis_results(video_id)
        except Exception:
            video_rec = None
            analysis = {}

        filename = video_rec.filename if video_rec else "this video"
        has_tx = bool(analysis.get("transcription"))
        has_vis = bool(analysis.get("vision"))

        if has_tx or has_vis:
            done: list[str] = []
            if has_tx:
                done.append("transcription")
            if has_vis:
                done.append("visual analysis")
            content = (
                f"Hey! I'm working with **{filename}**.\n\n"
                f"I've already run {' and '.join(done)} on it. You can ask me:\n\n"
                "- What was said or discussed\n"
                "- Who was speaking\n"
                "- What objects are visible\n"
                "- What text appears on screen\n"
                "- Whether there are any charts or graphs\n\n"
                "Or I can generate a **PDF** or **PowerPoint** report. What would you like to know?"
            )
        else:
            content = (
                f"Hey! I can see you've uploaded **{filename}**.\n\n"
                "I haven't analysed it yet — would you like me to run an analysis? "
                "I can transcribe the audio, detect objects, extract on-screen text, "
                "find charts, and generate reports.\n\n"
                "Just say **\"analyse the video\"** or pick a specific task."
            )

        yield CompleteEvent(
            full_content=content,
            confidence=1.0,
            agent_kind=AgentKind.ORCHESTRATOR,
        )

    async def _contextual_response(
        self, message: str, video_id: str | None
    ) -> AsyncIterator[AgentEvent]:
        """Answer questions by reading stored analysis results from the database."""
        if not video_id:
            yield CompleteEvent(
                full_content=(
                    "I don't have a video selected right now. Upload one and I can "
                    "answer questions about its content, transcript, objects, and more."
                ),
                confidence=1.0,
                agent_kind=AgentKind.ORCHESTRATOR,
            )
            return

        try:
            video_rec = await self._videos.get(video_id)
            analysis = await self._videos.get_all_analysis_results(video_id)
        except Exception:
            analysis = {}
            video_rec = None

        filename = video_rec.filename if video_rec else "this video"
        tx: dict = analysis.get("transcription") or {}
        vision: dict = analysis.get("vision") or {}

        if not tx and not vision:
            yield CompleteEvent(
                full_content=(
                    f"I haven't analysed **{filename}** yet.\n\n"
                    "Would you like me to run an analysis? I can:\n\n"
                    "- Transcribe the audio\n"
                    "- Detect objects and describe scenes\n"
                    "- Extract on-screen text\n"
                    "- Find charts and graphs\n\n"
                    "Just ask me to **\"analyse the video\"** or pick a specific task."
                ),
                confidence=0.95,
                agent_kind=AgentKind.ORCHESTRATOR,
            )
            return

        msg = message.lower()
        parts: list[str] = []

        # Detect what the question is about
        wants_summary = any(w in msg for w in [
            "summary", "summarize", "summarise", "about", "overview", "topic",
            "main", "tell me", "what is", "what's it", "what was", "what were",
            "discussed", "talking about",
        ])
        wants_speakers = any(w in msg for w in [
            "speaker", "who", "person", "people", "voice", "talking",
        ])
        wants_transcript = any(w in msg for w in [
            "said", "spoke", "spoken", "dialogue", "words", "transcript",
            "mention", "talk",
        ]) and not wants_summary
        wants_objects = any(w in msg for w in [
            "object", "thing", "item", "see", "appear", "visible", "show",
            "contain", "found", "detect", "identify", "present",
        ])
        wants_ocr = any(w in msg for w in [
            "text", "screen", "written", "display", "read",
        ])
        wants_graphs = any(w in msg for w in [
            "chart", "graph", "diagram", "plot", "data",
        ])

        # If the message is very short / general, give an overview of everything
        is_general = len(message.strip()) < 30 or any(w in msg for w in [
            "what can", "what do you know", "what have you", "what did you find",
            "results", "show me", "any results",
        ])

        # ── Summary / topic ────────────────────────────────────────────────────
        if (wants_summary or is_general) and tx.get("summary"):
            parts.append(f"**Summary**\n\n{tx['summary']}")

        # ── Speakers ───────────────────────────────────────────────────────────
        if wants_speakers and tx.get("speaker_turns"):
            speakers: list[str] = []
            seen: set[str] = set()
            for turn in tx["speaker_turns"]:
                sp = turn.get("speaker", "Unknown")
                if sp not in seen:
                    seen.add(sp)
                    speakers.append(sp)
            n = len(speakers)
            speaker_list = ", ".join(f"**{s}**" for s in speakers[:6])
            parts.append(
                f"**Speakers detected**\n\n"
                f"{n} speaker{'s' if n != 1 else ''}: {speaker_list}"
            )

        # ── Transcript preview ─────────────────────────────────────────────────
        if wants_transcript and tx.get("text"):
            preview = tx["text"][:600].rstrip()
            if len(tx["text"]) > 600:
                preview += "…"
            parts.append(f"**Transcript (preview)**\n\n{preview}")

        # ── Detected objects ───────────────────────────────────────────────────
        if (wants_objects or is_general) and vision.get("detected_objects"):
            counts: dict[str, int] = {}
            for obj in vision["detected_objects"]:
                label = obj.get("label", "unknown")
                counts[label] = counts.get(label, 0) + 1
            top = sorted(counts.items(), key=lambda x: -x[1])[:8]
            obj_lines = "\n".join(f"- **{lbl}** ({cnt}×)" for lbl, cnt in top)
            parts.append(f"**Detected objects**\n\n{obj_lines}")

        # ── OCR text ───────────────────────────────────────────────────────────
        if (wants_ocr or is_general) and vision.get("ocr_text_blocks"):
            raw = [b.get("text", "") for b in vision["ocr_text_blocks"] if b.get("text")]
            unique = list(dict.fromkeys(t.strip() for t in raw if t.strip()))[:8]
            if unique:
                text_lines = "\n".join(f'- "{t}"' for t in unique)
                parts.append(f"**On-screen text**\n\n{text_lines}")

        # ── Charts / graphs ────────────────────────────────────────────────────
        if (wants_graphs or is_general) and vision.get("graph_detections"):
            graphs = vision["graph_detections"]
            g_count = len(graphs)
            g_types = [g.get("graph_type", "unknown").replace("_", " ").title() for g in graphs[:6]]
            graph_lines = "\n".join(f"- {gt}" for gt in g_types)
            parts.append(
                f"**Charts & graphs**\n\n"
                f"Found {g_count} chart{'s' if g_count != 1 else ''}:\n{graph_lines}"
            )

        # ── Fallback if nothing matched ────────────────────────────────────────
        if not parts:
            avail: list[str] = []
            if tx.get("text"):
                lang = tx.get("language", "")
                avail.append(f"transcript{f' ({lang.upper()})' if lang else ''}")
            if vision.get("detected_objects"):
                avail.append(f"{len(vision['detected_objects'])} objects")
            if vision.get("ocr_text_blocks"):
                avail.append(f"{len(vision['ocr_text_blocks'])} text blocks")
            if vision.get("graph_detections"):
                avail.append(f"{len(vision['graph_detections'])} charts")

            if avail:
                parts.append(
                    f"I have analysis data for **{filename}**: "
                    + ", ".join(avail)
                    + ".\n\nWhat would you like to know? "
                    "You can ask about the transcript, speakers, objects, on-screen text, or charts."
                )
            else:
                parts.append(
                    "I have some analysis data for this video. "
                    "Ask me about the transcript, speakers, objects, text, or charts."
                )

        yield CompleteEvent(
            full_content="\n\n".join(parts),
            confidence=0.9,
            agent_kind=AgentKind.ORCHESTRATOR,
        )

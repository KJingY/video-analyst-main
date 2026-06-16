"""Unit tests for Phase 4 agent layer.

Tests cover intent detection, orchestrator routing logic, and event types.
No gRPC connections or MCP subprocess calls are made — sub-agents are mocked.
"""
from __future__ import annotations

import sys
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_ROOT))


# ── Intent detection ──────────────────────────────────────────────────────────

class TestIntentDetection:
    def test_transcribe_intent(self):
        from src.agents.intent import detect_intent, Intent
        r = detect_intent("please transcribe the audio")
        assert r.intent == Intent.TRANSCRIBE
        assert r.confidence > 0.65

    def test_summarize_intent(self):
        from src.agents.intent import detect_intent, Intent
        r = detect_intent("give me a tldr of what was discussed")
        assert r.intent == Intent.SUMMARIZE
        assert r.confidence > 0.65

    def test_detect_objects_intent(self):
        from src.agents.intent import detect_intent, Intent
        r = detect_intent("detect objects in the video")
        assert r.intent == Intent.DETECT_OBJECTS
        assert r.confidence > 0.65

    def test_describe_visual_intent(self):
        from src.agents.intent import detect_intent, Intent
        r = detect_intent("describe what happens in this video visually")
        assert r.intent == Intent.DESCRIBE_VISUAL
        assert r.confidence > 0.5

    def test_ocr_intent(self):
        from src.agents.intent import detect_intent, Intent
        r = detect_intent("extract text on screen using ocr")
        assert r.intent == Intent.OCR
        assert r.confidence > 0.65

    def test_graph_intent(self):
        from src.agents.intent import detect_intent, Intent
        r = detect_intent("detect any bar charts or pie charts")
        assert r.intent == Intent.DETECT_GRAPHS
        assert r.confidence > 0.5

    def test_report_intent(self):
        from src.agents.intent import detect_intent, Intent
        r = detect_intent("generate a pdf report")
        assert r.intent == Intent.GENERATE_REPORT
        assert r.confidence > 0.65

    def test_full_analysis_intent(self):
        from src.agents.intent import detect_intent, Intent
        r = detect_intent("run a full analysis of the video")
        assert r.intent == Intent.FULL_ANALYSIS
        assert r.confidence > 0.65

    def test_ambiguous_returns_low_confidence(self):
        from src.agents.intent import detect_intent
        r = detect_intent("hello there how are you")
        # Vague message should produce low confidence on any intent
        assert r.confidence < 0.65

    def test_empty_message(self):
        from src.agents.intent import detect_intent, Intent
        r = detect_intent("")
        assert r.confidence == 0.0

    def test_confidence_clamped_to_1(self):
        from src.agents.intent import detect_intent
        r = detect_intent(
            "transcribe transcript speech to text what was said spoken words"
        )
        assert r.confidence <= 1.0

    def test_secondary_intent_present(self):
        from src.agents.intent import detect_intent, Intent
        # "summarize the transcript" touches both SUMMARIZE and TRANSCRIBE
        r = detect_intent("summarize the transcript audio")
        assert r.secondary is not None

    def test_intent_from_option_round_trip(self):
        from src.agents.intent import clarification_options, intent_from_option, IntentResult, Intent
        result = IntentResult(intent=Intent.TRANSCRIBE, confidence=0.4)
        options = clarification_options(result)
        assert options  # at least one option
        recovered = intent_from_option(options[0])
        assert recovered == Intent.TRANSCRIBE

    def test_clarification_options_always_includes_full_analysis(self):
        from src.agents.intent import clarification_options, IntentResult, Intent
        result = IntentResult(intent=Intent.OCR, confidence=0.2)
        options = clarification_options(result)
        assert any("full" in o.lower() for o in options)


# ── Agent events ──────────────────────────────────────────────────────────────

class TestAgentEvents:
    def test_thinking_event(self):
        from src.agents.events import ThinkingEvent, AgentKind
        ev = ThinkingEvent(agent=AgentKind.ORCHESTRATOR, thought="routing…", confidence=0.9)
        assert ev.agent == AgentKind.ORCHESTRATOR
        assert ev.confidence == 0.9

    def test_complete_event_defaults(self):
        from src.agents.events import CompleteEvent, AgentKind
        ev = CompleteEvent(full_content="done", confidence=0.8, agent_kind=AgentKind.TRANSCRIPTION)
        assert ev.tools_called == []
        assert ev.generated_files == []

    def test_clarification_event(self):
        from src.agents.events import ClarificationEvent
        ev = ClarificationEvent(
            clarification_id="abc",
            question="What do you want?",
            options=["A", "B"],
            confidence=0.3,
        )
        assert len(ev.options) == 2
        assert ev.clarification_id == "abc"
        assert ev.confidence == 0.3


# ── Orchestrator routing ──────────────────────────────────────────────────────

class TestOrchestratorRouting:
    def _make_orchestrator(self):
        from src.agents.orchestrator import Orchestrator
        from unittest.mock import MagicMock

        settings = MagicMock()
        settings.clarification_threshold = 0.65
        settings.output_dir = Path("/tmp/test")

        registry = MagicMock()
        videos = MagicMock()
        videos.get = AsyncMock(return_value=MagicMock(absolute_path="/tmp/video.mp4"))

        orch = Orchestrator(registry, settings, videos)
        return orch

    @pytest.mark.asyncio
    async def test_no_video_id_returns_message(self):
        from src.agents.events import CompleteEvent
        orch = self._make_orchestrator()

        events = []
        async for ev in orch.handle_message("transcribe the audio", video_id=None):
            events.append(ev)

        complete = [e for e in events if isinstance(e, CompleteEvent)]
        assert complete
        assert "upload" in complete[0].full_content.lower() or "select" in complete[0].full_content.lower()

    @pytest.mark.asyncio
    async def test_ambiguous_triggers_clarification(self):
        from src.agents.events import ClarificationEvent
        orch = self._make_orchestrator()

        events = []
        async for ev in orch.handle_message("do the thing", video_id="vid-123"):
            events.append(ev)

        clarif = [e for e in events if isinstance(e, ClarificationEvent)]
        assert clarif, "Expected a ClarificationEvent for ambiguous message"
        assert len(clarif[0].options) >= 2

    @pytest.mark.asyncio
    async def test_pending_clarification_stored(self):
        from src.agents.events import ClarificationEvent
        orch = self._make_orchestrator()

        events = []
        async for ev in orch.handle_message("help", video_id="vid-123"):
            events.append(ev)

        clarif = [e for e in events if isinstance(e, ClarificationEvent)]
        if clarif:
            cid = clarif[0].clarification_id
            assert cid in orch._pending

    @pytest.mark.asyncio
    async def test_general_query_no_video(self):
        from src.agents.events import CompleteEvent
        orch = self._make_orchestrator()

        # "tell me about" is a GENERAL_QUERY keyword — gives high confidence
        events = []
        async for ev in orch.handle_message("tell me about what you can do", video_id=None):
            events.append(ev)

        complete = [e for e in events if isinstance(e, CompleteEvent)]
        assert complete
        assert "upload" in complete[0].full_content.lower()

    @pytest.mark.asyncio
    async def test_clarification_response_routes_correctly(self):
        from src.agents.events import ThinkingEvent
        orch = self._make_orchestrator()

        # Fake a pending clarification
        cid = "test-clarif-id"
        orch._pending[cid] = {
            "video_id": "vid-123",
            "original_message": "do something",
            "intent_result": MagicMock(intent=MagicMock(value="general_query")),
        }

        # Mock the sub-agent so it doesn't actually call MCP
        from src.agents.events import CompleteEvent, AgentKind
        async def _fake_general(*args, **kwargs):
            yield CompleteEvent(
                full_content="Here is what I can do.",
                confidence=1.0,
                agent_kind=AgentKind.ORCHESTRATOR,
            )

        with patch.object(orch, "_general_response", side_effect=_fake_general):
            events = []
            async for ev in orch.handle_clarification(
                cid, "Run a full analysis (all of the above)", video_id="vid-123"
            ):
                events.append(ev)

        # Clarification should be consumed from pending
        assert cid not in orch._pending


# ── Analysis pipeline progress tracking ───────────────────────────────────────

class TestAnalysisPipelineProgress:
    def test_get_progress_missing(self):
        from src.agents.analysis_pipeline import get_progress
        assert get_progress("nonexistent-id") is None

    def test_pipeline_progress_defaults(self):
        from src.agents.analysis_pipeline import PipelineProgress
        p = PipelineProgress(analysis_id="a", video_id="v")
        assert p.status == "pending"
        assert p.progress == 0.0

    def test_update_helper(self):
        from src.agents.analysis_pipeline import PipelineProgress, _update
        p = PipelineProgress(analysis_id="a", video_id="v")
        _update(p, "transcribe", 0.35, "Transcribing…")
        assert p.stage == "transcribe"
        assert p.progress == 0.35
        assert p.status == "in_progress"

    def test_update_completed_status(self):
        from src.agents.analysis_pipeline import PipelineProgress, _update
        p = PipelineProgress(analysis_id="a", video_id="v")
        _update(p, "done", 1.0, "Complete", status="completed")
        assert p.status == "completed"
        assert p.progress == 1.0

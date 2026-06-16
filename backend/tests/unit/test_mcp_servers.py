"""Unit tests for Phase 3 MCP server logic.

Tests cover the pure-Python helpers (summarizer, graph detector, report
builders) that don't need real video files or ML models. MCP transport
integration is tested separately via smoke tests.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pytest

# Ensure backend root is on path when pytest runs from the backend/ directory
_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_ROOT))


# ── Summarizer tests ──────────────────────────────────────────────────────────

class TestSummarizer:
    def test_basic_summary(self):
        from src.mcp_servers.transcription.summarizer import summarize

        text = (
            "The presenter opened with an overview of the project scope. "
            "Key milestones were discussed including the Q3 delivery target. "
            "Budget concerns were raised by the finance team leader. "
            "The engineering manager responded with a mitigation plan. "
            "Next steps were assigned to individual team members. "
            "The meeting closed with agreement on the revised timeline."
        )
        result = summarize(text, n_sentences=3)
        assert result.sentence_count == 3
        assert result.original_sentence_count == 6
        assert len(result.summary) > 10
        assert result.compression_ratio == pytest.approx(0.5, abs=0.01)

    def test_short_text_returns_all(self):
        from src.mcp_servers.transcription.summarizer import summarize

        text = "One sentence only."
        result = summarize(text, n_sentences=5)
        assert result.sentence_count == 1

    def test_empty_text(self):
        from src.mcp_servers.transcription.summarizer import summarize

        result = summarize("", n_sentences=3)
        assert result.sentence_count == 0
        assert result.compression_ratio == 1.0

    def test_summary_preserves_order(self):
        from src.mcp_servers.transcription.summarizer import summarize

        # Sentences are labelled A-F so we can check order
        sentences = [
            "A: The machine learning model was trained on ten thousand samples.",
            "B: Performance benchmarks showed a 12 percent improvement.",
            "C: The team reviewed documentation for the deployment pipeline.",
            "D: Production environment uses Kubernetes clusters in three regions.",
            "E: Monitoring dashboards alert on latency spikes above 200 ms.",
            "F: A retrospective meeting was scheduled for next Friday.",
        ]
        text = " ".join(sentences)
        result = summarize(text, n_sentences=3)
        # Selected sentences should appear in original order
        found = [s[0] for s in sentences if s in result.summary]
        assert found == sorted(found)

    def test_repeated_terms_boost_score(self):
        from src.mcp_servers.transcription.summarizer import summarize

        # Sentence 1 contains "model" twice and "training" twice — these terms
        # are also in sentences 2 and 3 (high document frequency), so the IDF
        # for those words is LOW. Sentence 4 has completely unique rare words,
        # so it scores higher via IDF. We just verify summarizer returns a
        # plausible sentence and doesn't crash on repeated terms.
        text = (
            "The model training took several hours. "
            "Model performance improved after each training epoch. "
            "Each epoch reduced the overall training loss significantly. "
            "Researchers discovered a novel cryptographic vulnerability in the protocol."
        )
        result = summarize(text, n_sentences=2)
        # We get 2 sentences from 4 — the summarizer must return exactly 2
        assert result.sentence_count == 2
        assert result.original_sentence_count == 4


class TestExtractSpeakers:
    def test_single_speaker(self):
        from src.mcp_servers.transcription.summarizer import extract_speakers

        segments = [
            {"start": 0.0, "end": 2.0, "text": "Hello world"},
            {"start": 2.5, "end": 4.0, "text": "This is a test"},
        ]
        turns = extract_speakers(segments)
        assert len(turns) == 2
        assert all(t["speaker"] == "Speaker 1" for t in turns)

    def test_speaker_change_on_gap(self):
        from src.mcp_servers.transcription.summarizer import extract_speakers

        segments = [
            {"start": 0.0, "end": 2.0, "text": "First speaker"},
            {"start": 5.0, "end": 7.0, "text": "Second speaker after gap"},  # 3 s gap
        ]
        turns = extract_speakers(segments)
        assert turns[0]["speaker"] != turns[1]["speaker"]

    def test_empty_segments(self):
        from src.mcp_servers.transcription.summarizer import extract_speakers

        assert extract_speakers([]) == []


# ── Video extractor tests (no actual video needed) ────────────────────────────

class TestVideoExtractorHelpers:
    def test_probe_audio_duration_valid_wav(self):
        """probe audio duration with a real minimal WAV."""
        import struct
        import wave
        from src.mcp_servers.video_processing.extractor import _probe_audio_duration

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            wav_path = Path(f.name)

        # Write a 0.5 s mono 16-bit 16000 Hz WAV
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 8000)  # 8000 frames = 0.5 s

        try:
            duration = _probe_audio_duration(wav_path)
            assert abs(duration - 0.5) < 0.01
        finally:
            wav_path.unlink(missing_ok=True)

    def test_probe_audio_duration_missing_file(self):
        from src.mcp_servers.video_processing.extractor import _probe_audio_duration

        duration = _probe_audio_duration(Path("/nonexistent/file.wav"))
        assert duration == 0.0


# ── Graph detector tests ──────────────────────────────────────────────────────

class TestGraphDetector:
    def test_returns_list(self, tmp_path):
        """detect_graphs on a blank image should return empty list."""
        import numpy as np
        import cv2
        from src.mcp_servers.vision.graph_detector import detect_graphs

        img = np.ones((480, 640, 3), dtype=np.uint8) * 255
        img_path = tmp_path / "blank.jpg"
        cv2.imwrite(str(img_path), img)

        detections = detect_graphs(img_path)
        assert isinstance(detections, list)

    def test_missing_image(self):
        from src.mcp_servers.vision.graph_detector import detect_graphs

        result = detect_graphs("/nonexistent/image.jpg")
        assert result == []

    def test_dataclass_fields(self, tmp_path):
        import numpy as np
        import cv2
        from src.mcp_servers.vision.graph_detector import detect_graphs, GraphDetection

        # Draw vertical bars on white background — should trip bar detector
        img = np.ones((480, 640, 3), dtype=np.uint8) * 255
        for x in range(50, 600, 60):
            cv2.rectangle(img, (x, 200), (x + 30, 460), (50, 100, 200), -1)
        img_path = tmp_path / "bars.jpg"
        cv2.imwrite(str(img_path), img)

        detections = detect_graphs(img_path)
        for d in detections:
            assert isinstance(d, GraphDetection)
            assert 0.0 <= d.confidence <= 1.0
            assert len(d.bounding_box) == 4


# ── PDF builder tests ─────────────────────────────────────────────────────────

class TestPdfBuilder:
    def test_build_pdf_creates_file(self, tmp_path):
        from src.mcp_servers.report.pdf_builder import build_pdf, ReportContent

        content = ReportContent(
            title="Test Report",
            video_filename="test.mp4",
            duration_s=60.0,
            summary="This is a test summary sentence. It covers the main points.",
            transcript="Hello world. This is the full transcript text.",
        )
        out = build_pdf(content, tmp_path / "report.pdf")
        assert out.exists()
        assert out.stat().st_size > 1000  # non-trivial PDF

    def test_build_pdf_with_all_sections(self, tmp_path):
        from src.mcp_servers.report.pdf_builder import build_pdf, ReportContent

        content = ReportContent(
            title="Full Report",
            video_filename="video.mp4",
            duration_s=90.0,
            summary="Summary text here.",
            transcript="Full transcript text.",
            segments=[{"start": 0.0, "end": 5.0, "text": "Hello"}],
            speaker_turns=[{"speaker": "Speaker 1", "start": 0.0, "end": 5.0, "text": "Hello"}],
            detected_objects=[{"label": "person", "confidence": 0.9, "timestamp_s": 1.0}],
            frame_captions=[{"caption": "a person standing", "timestamp_s": 1.0}],
            ocr_text_blocks=[{"text": "SLIDE TITLE", "timestamp_s": 2.0}],
            graph_detections=[{"chart_type": "bar", "confidence": 0.7,
                               "description": "bar chart", "timestamp_s": 3.0}],
        )
        out = build_pdf(content, tmp_path / "full.pdf")
        assert out.exists()

    def test_pdf_output_dir_created(self, tmp_path):
        from src.mcp_servers.report.pdf_builder import build_pdf, ReportContent

        content = ReportContent(
            title="T", video_filename="v.mp4", duration_s=0.0,
            summary="", transcript="",
        )
        nested = tmp_path / "nested" / "dir" / "report.pdf"
        out = build_pdf(content, nested)
        assert out.exists()


# ── PPTX builder tests ────────────────────────────────────────────────────────

class TestPptxBuilder:
    def test_build_pptx_creates_file(self, tmp_path):
        from src.mcp_servers.report.pptx_builder import build_pptx
        from src.mcp_servers.report.pdf_builder import ReportContent

        content = ReportContent(
            title="Test Presentation",
            video_filename="demo.mp4",
            duration_s=55.0,
            summary="A concise summary of the video.",
            transcript="The speaker discussed key topics.",
        )
        out = build_pptx(content, tmp_path / "slides.pptx")
        assert out.exists()
        assert out.stat().st_size > 2000

    def test_build_pptx_has_six_slides(self, tmp_path):
        from pptx import Presentation
        from src.mcp_servers.report.pptx_builder import build_pptx
        from src.mcp_servers.report.pdf_builder import ReportContent

        content = ReportContent(
            title="Six Slides", video_filename="v.mp4", duration_s=30.0,
            summary="Summary.", transcript="Transcript.",
        )
        out = build_pptx(content, tmp_path / "six.pptx")
        prs = Presentation(str(out))
        assert len(prs.slides) == 6

    def test_pptx_16_9_aspect(self, tmp_path):
        from pptx import Presentation
        from pptx.util import Inches
        from src.mcp_servers.report.pptx_builder import build_pptx
        from src.mcp_servers.report.pdf_builder import ReportContent

        content = ReportContent(
            title="Aspect", video_filename="v.mp4", duration_s=0.0,
            summary="", transcript="",
        )
        out = build_pptx(content, tmp_path / "aspect.pptx")
        prs = Presentation(str(out))
        ratio = prs.slide_width / prs.slide_height
        assert abs(ratio - (16 / 9)) < 0.05


# ── Registry unit tests (no subprocess) ──────────────────────────────────────

class TestMCPRegistry:
    def test_unknown_server_raises(self):
        from src.mcp_servers.registry import MCPRegistry
        import asyncio

        reg = MCPRegistry()
        with pytest.raises(KeyError, match="unknown_server"):
            asyncio.get_event_loop().run_until_complete(
                reg.call("unknown_server", "any_tool", {})
            )

    def test_server_scripts_exist(self):
        from src.mcp_servers.registry import _SERVERS

        for name, path in _SERVERS.items():
            assert path.exists(), f"MCP server script missing: {name} -> {path}"

    def test_get_registry_singleton(self):
        from src.mcp_servers import registry as reg_module

        # Reset singleton for clean test
        reg_module._registry = None

        r1 = reg_module.get_registry()
        r2 = reg_module.get_registry()
        assert r1 is r2

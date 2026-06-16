"""Intent detection for the orchestrator.

Uses weighted keyword matching — no ML required.  Each candidate intent has a
set of trigger phrases.  The text is tokenised and matched against phrases.
Confidence is the normalised weighted hit count.

If the top intent confidence falls below the configured threshold the
orchestrator should ask the user for clarification.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class Intent(str, Enum):
    GREETING = "greeting"
    TRANSCRIBE = "transcribe"
    SUMMARIZE = "summarize"
    DETECT_OBJECTS = "detect_objects"
    DESCRIBE_VISUAL = "describe_visual"
    OCR = "ocr"
    DETECT_GRAPHS = "detect_graphs"
    GENERATE_REPORT = "generate_report"
    FULL_ANALYSIS = "full_analysis"
    CONTEXTUAL_QUERY = "contextual_query"
    GENERAL_QUERY = "general_query"


@dataclass
class IntentResult:
    intent: Intent
    confidence: float
    secondary: Intent | None = None
    secondary_confidence: float = 0.0

    @property
    def needs_clarification(self) -> bool:
        """True when confidence is below the built-in low threshold (0.3).

        The caller should compare against the user-configured threshold
        (default 0.40) for HITL; this property is only for truly ambiguous
        messages where we have essentially no signal.
        """
        return self.confidence < 0.30


# ── Phrase matching ────────────────────────────────────────────────────────────

def _phrase_in_text(phrase: str, text: str) -> bool:
    """Match phrase in text with word-boundary awareness.

    - Phrases with spaces: plain substring (spaces provide implicit boundaries).
    - Short single words (≤3 chars, e.g. 'hi', 'hey'): both boundaries to prevent
      false positives like 'hi' inside 'this' or 'history'.
    - Longer single words (>3 chars): left boundary only, allowing plurals and
      derived forms ('chart' matches 'charts', 'describe' matches 'described').
    """
    if " " not in phrase:
        if len(phrase) <= 3:
            return bool(re.search(r"\b" + re.escape(phrase) + r"\b", text))
        return bool(re.search(r"\b" + re.escape(phrase), text))
    return phrase in text


# ── Keyword / phrase tables ────────────────────────────────────────────────────
# Each tuple is (phrase, weight).  Longer / more specific phrases get higher
# weight so "transcribe audio" > "audio".

_KEYWORD_MAP: dict[Intent, list[tuple[str, float]]] = {
    # ── Greetings & social ────────────────────────────────────────────────────
    Intent.GREETING: [
        ("hi", 2.0),
        ("hello", 2.0),
        ("hey", 0.9),
        ("howdy", 2.0),
        ("greetings", 2.0),
        ("good morning", 2.0),
        ("good afternoon", 2.0),
        ("good evening", 2.0),
        ("how are you", 2.0),
        ("how's it going", 2.0),
        ("what's up", 0.9),
        ("thanks", 1.2),
        ("thank you", 1.2),
        ("cheers", 1.2),
        ("nice one", 1.0),
        ("awesome", 0.8),
        ("great job", 1.0),
    ],

    # ── Transcription ─────────────────────────────────────────────────────────
    Intent.TRANSCRIBE: [
        ("transcribe", 1.0),
        ("transcript", 1.0),
        ("speech to text", 1.5),
        ("what was said", 1.2),
        ("spoken words", 1.2),
        ("what did they say", 1.2),
        ("audio text", 1.1),
        ("dialogue", 0.8),
        ("narration", 0.8),
        ("subtitles", 0.9),
        ("closed captions", 0.9),
    ],

    # ── Summarisation ─────────────────────────────────────────────────────────
    Intent.SUMMARIZE: [
        ("summarize", 1.0),
        ("summarise", 1.0),
        ("summary", 1.0),
        ("brief", 0.7),
        ("tldr", 1.2),
        ("tl;dr", 1.2),
        ("overview", 0.8),
        ("gist", 0.9),
        ("short version", 1.1),
        ("key points", 1.0),
        ("main points", 1.0),
    ],

    # ── Object detection ──────────────────────────────────────────────────────
    Intent.DETECT_OBJECTS: [
        ("detect objects", 1.5),
        ("object detection", 1.5),
        ("identify objects", 1.3),
        ("what objects", 1.2),
        ("what things", 1.0),
        ("what items", 1.0),
        ("how many people", 1.2),
        ("count people", 1.2),
        ("detect people", 1.2),
        ("what's in the video", 1.1),
        ("whats in the video", 1.1),
    ],

    # ── Visual description ────────────────────────────────────────────────────
    Intent.DESCRIBE_VISUAL: [
        ("describe", 0.9),
        ("caption", 0.9),
        ("what happens", 1.0),
        ("what is happening", 1.0),
        ("what's happening", 1.0),
        ("scene description", 1.2),
        ("visual description", 1.2),
        ("describe the video", 1.3),
        ("describe what", 1.1),
        ("appearance", 0.7),
        ("visually", 0.8),
    ],

    # ── OCR ───────────────────────────────────────────────────────────────────
    Intent.OCR: [
        ("text on screen", 1.5),
        ("on screen text", 1.5),
        ("slide text", 1.3),
        ("text in video", 1.3),
        ("read the text", 1.2),
        ("ocr", 1.5),
        ("optical character", 1.5),
        ("labels", 0.7),
        ("signs", 0.7),
        ("written", 0.7),
        ("words on", 1.0),
        ("on screen", 1.0),
        ("say on screen", 1.3),
        ("written on", 1.0),
    ],

    # ── Graph / chart detection ───────────────────────────────────────────────
    Intent.DETECT_GRAPHS: [
        ("chart", 1.0),
        ("graph", 1.0),
        ("diagram", 1.0),
        ("bar chart", 1.3),
        ("pie chart", 1.3),
        ("line graph", 1.3),
        ("data visualization", 1.4),
        ("data visualisation", 1.4),
        ("table", 0.8),
        ("plot", 0.9),
        ("infographic", 1.1),
    ],

    # ── Report generation ─────────────────────────────────────────────────────
    Intent.GENERATE_REPORT: [
        ("report", 1.0),
        ("generate report", 1.5),
        ("create report", 1.5),
        ("pdf", 1.2),
        ("pptx", 1.3),
        ("powerpoint", 1.2),
        ("presentation", 1.0),
        ("export", 0.8),
        ("document", 0.8),
        ("download", 0.7),
    ],

    # ── Full analysis ─────────────────────────────────────────────────────────
    Intent.FULL_ANALYSIS: [
        ("full analysis", 1.5),
        ("analyze", 1.0),
        ("analyse", 1.0),
        ("full report", 1.3),
        ("everything", 1.0),
        ("complete analysis", 1.5),
        ("all of it", 1.1),
        ("run all", 1.2),
        ("do everything", 1.2),
        ("analyze the video", 1.3),
        ("analyse the video", 1.3),
    ],

    # ── Contextual Q&A (query existing analysis results) ─────────────────────
    # Matches natural language questions about what was found / analysed so far,
    # rather than requests to run new analysis tools.
    Intent.CONTEXTUAL_QUERY: [
        ("what did you find", 1.5),
        ("what did you detect", 1.5),
        ("what can you tell me", 1.5),
        ("what have you found", 1.5),
        ("tell me about the video", 1.5),
        ("what do you know", 1.3),
        ("what is in the video", 1.2),
        ("what's in the video", 1.2),
        ("any results", 1.2),
        ("show me results", 1.2),
        ("what did you", 1.0),
        ("did you find", 1.1),
        ("is there", 0.8),
        ("are there", 0.8),
        ("any people", 1.1),
        ("any text", 1.0),
        ("any charts", 1.0),
        ("any graphs", 1.0),
        ("who is speaking", 1.2),
        ("who was speaking", 1.2),
        ("who speaks", 1.2),
        ("how many speakers", 1.2),
        ("what language", 1.2),
        ("what topic", 1.0),
        ("main topic", 1.0),
        ("what's this about", 1.3),
        ("what is this about", 1.3),
        ("tell me more", 1.3),
        ("more details", 1.2),
        ("what about", 0.6),
        ("what was discussed", 1.3),
        ("what was talked about", 1.3),
        ("what were they talking about", 1.5),
        ("what can you see", 1.2),
        ("what do you see", 1.2),
        ("what objects did you", 1.3),
        ("any information", 0.9),
    ],

    # ── General / catch-all ───────────────────────────────────────────────────
    Intent.GENERAL_QUERY: [
        ("what is", 0.3),
        ("how does", 0.3),
        ("tell me about", 0.4),
        ("explain", 0.4),
        ("help", 0.3),
    ],
}


def _normalise(text: str) -> str:
    return text.lower().strip()


def detect_intent(text: str) -> IntentResult:
    """Detect the primary (and optional secondary) intent in *text*.

    Returns an IntentResult with confidence in [0, 1].  When confidence
    is below the configured HITL threshold the orchestrator should emit a
    ClarificationRequestEvent.
    """
    norm = _normalise(text)

    scores: dict[Intent, float] = {}
    for intent, phrases in _KEYWORD_MAP.items():
        max_w = max(w for _, w in phrases)
        hit = sum(w for phrase, w in phrases if _phrase_in_text(phrase, norm))
        scores[intent] = hit / max_w if max_w else 0.0

    ranked = sorted(scores.items(), key=lambda x: -x[1])
    top_intent, top_score = ranked[0]
    second_intent, second_score = ranked[1] if len(ranked) > 1 else (None, 0.0)

    confidence = min(top_score, 1.0)
    secondary = second_intent if second_score > 0 else None
    secondary_conf = min(second_score * 3.5, 1.0) if secondary else 0.0

    return IntentResult(
        intent=top_intent,
        confidence=round(confidence, 3),
        secondary=secondary,
        secondary_confidence=round(secondary_conf, 3),
    )


def clarification_options(result: IntentResult) -> list[str]:
    """Return a list of human-readable options for a clarification request."""
    _labels: dict[Intent, str] = {
        Intent.TRANSCRIBE:      "Transcribe the audio to text",
        Intent.SUMMARIZE:       "Summarise the transcript",
        Intent.DETECT_OBJECTS:  "Detect objects in the video frames",
        Intent.DESCRIBE_VISUAL: "Describe what's happening visually",
        Intent.OCR:             "Extract text shown on screen (OCR)",
        Intent.DETECT_GRAPHS:   "Detect charts and graphs",
        Intent.GENERATE_REPORT: "Generate a PDF or PPTX report",
        Intent.FULL_ANALYSIS:   "Run a full analysis (all of the above)",
    }
    options = []
    for intent in [result.intent, result.secondary]:
        if intent and intent in _labels and _labels[intent] not in options:
            options.append(_labels[intent])
    if _labels[Intent.FULL_ANALYSIS] not in options:
        options.append(_labels[Intent.FULL_ANALYSIS])
    return options


_OPTION_TO_INTENT: dict[str, Intent] = {
    "transcribe the audio to text": Intent.TRANSCRIBE,
    "summarise the transcript": Intent.SUMMARIZE,
    "detect objects in the video frames": Intent.DETECT_OBJECTS,
    "describe what's happening visually": Intent.DESCRIBE_VISUAL,
    "extract text shown on screen (ocr)": Intent.OCR,
    "detect charts and graphs": Intent.DETECT_GRAPHS,
    "generate a pdf or pptx report": Intent.GENERATE_REPORT,
    "run a full analysis (all of the above)": Intent.FULL_ANALYSIS,
}


def intent_from_option(chosen_option: str) -> Intent:
    """Map a clarification option string back to an Intent enum."""
    return _OPTION_TO_INTENT.get(chosen_option.lower().strip(), Intent.FULL_ANALYSIS)

"""Pure-Python extractive summarizer — no ML models required.

Scores sentences by term frequency (TF) weighted by inverse document
frequency (IDF) approximation, then picks the top-N ranked sentences in
their original order.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass


@dataclass
class SummaryResult:
    summary: str
    sentence_count: int
    original_sentence_count: int
    compression_ratio: float


_STOP_WORDS = frozenset(
    "a an the and or but in on at to for of with by from is are was were be "
    "been being have has had do does did will would could should may might "
    "shall can this that these those it its they them their we our i you your "
    "he she his her him not no nor so yet both either neither each few more "
    "most other some such than then there when where while who which what how "
    "all any been also just than then if as up out about into through during "
    "before after above below between among because since until unless while "
    "although though even though so that in order that provided that".split()
)


def _tokenize(text: str) -> list[str]:
    return re.findall(r"\b[a-z]{3,}\b", text.lower())


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 10]


def _tf(tokens: list[str]) -> dict[str, float]:
    freq: dict[str, int] = {}
    for t in tokens:
        if t not in _STOP_WORDS:
            freq[t] = freq.get(t, 0) + 1
    total = sum(freq.values()) or 1
    return {w: c / total for w, c in freq.items()}


def _idf(sentences: list[list[str]]) -> dict[str, float]:
    n = len(sentences)
    doc_freq: dict[str, int] = {}
    for toks in sentences:
        for tok in set(toks):
            if tok not in _STOP_WORDS:
                doc_freq[tok] = doc_freq.get(tok, 0) + 1
    return {
        w: math.log((n + 1) / (df + 1)) + 1.0
        for w, df in doc_freq.items()
    }


def summarize(text: str, n_sentences: int = 5) -> SummaryResult:
    """Summarize *text* by selecting the top *n_sentences* scoring sentences.

    Uses TF-IDF scoring; sentences are returned in their original order.
    """
    sentences = _split_sentences(text)
    if not sentences:
        return SummaryResult(
            summary=text,
            sentence_count=0,
            original_sentence_count=0,
            compression_ratio=1.0,
        )

    n_sentences = min(n_sentences, len(sentences))
    tokenized = [_tokenize(s) for s in sentences]
    idf = _idf(tokenized)

    scores: list[float] = []
    for toks in tokenized:
        tf = _tf(toks)
        score = sum(tf.get(w, 0.0) * idf.get(w, 1.0) for w in tf)
        scores.append(score)

    ranked = sorted(range(len(sentences)), key=lambda i: scores[i], reverse=True)
    top_indices = sorted(ranked[:n_sentences])
    summary = " ".join(sentences[i] for i in top_indices)

    compression = n_sentences / len(sentences) if sentences else 1.0
    return SummaryResult(
        summary=summary,
        sentence_count=n_sentences,
        original_sentence_count=len(sentences),
        compression_ratio=round(compression, 3),
    )


def extract_speakers(transcript_segments: list[dict]) -> list[dict]:
    """Attempt speaker diarization from faster-whisper segment data.

    faster-whisper *base* model doesn't perform true diarisation, but the
    segment speaker field is None. We assign speaker labels by detecting
    speaking pauses > 1.5 s and treating them as speaker turns (heuristic).
    """
    if not transcript_segments:
        return []

    turns: list[dict] = []
    current_speaker = 1
    prev_end = 0.0
    GAP_THRESHOLD = 1.5  # seconds

    for seg in transcript_segments:
        start = seg.get("start", 0.0)
        end = seg.get("end", start)
        text = seg.get("text", "").strip()

        if start - prev_end > GAP_THRESHOLD and turns:
            current_speaker = 2 if current_speaker == 1 else 1

        turns.append(
            {
                "speaker": f"Speaker {current_speaker}",
                "start": start,
                "end": end,
                "text": text,
            }
        )
        prev_end = end

    return turns

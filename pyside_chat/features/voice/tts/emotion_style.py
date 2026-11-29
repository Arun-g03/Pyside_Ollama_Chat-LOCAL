"""
Map spoken text to OpenVoice emotion/style labels.

Used when openvoice_emotion is set to ``dynamic`` so TTS style follows
the content instead of a fixed dropdown value.

OpenVoice V1 maps each style to a different speaker embedding, so we:
- Prefer sticky / smoothed styles (avoid flipping every sentence)
- Merge adjacent same-style segments
- Keep extreme styles (shouting / terrified / whispering) for strong cues only
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

OPENVOICE_STYLES = {
    "default",
    "friendly",
    "cheerful",
    "excited",
    "sad",
    "angry",
    "terrified",
    "shouting",
    "whispering",
}

# Mild styles that keep a similar "person" feel even without tone lock
_MILD_STYLES = {"default", "friendly", "cheerful", "sad"}
_EXTREME_STYLES = {"shouting", "terrified", "whispering", "angry", "excited"}

# Explicit tags in model output: [excited] Hello!
_TAG_RE = re.compile(
    r"^\s*\[(default|friendly|cheerful|excited|sad|angry|terrified|shouting|whispering)\]\s*",
    re.IGNORECASE,
)

_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+|\n+")

_ANGRY = re.compile(
    r"\b(angry|furious|outraged|livid|enraged|hate you|unacceptable|"
    r"damn you|how dare)\b",
    re.I,
)
_SAD = re.compile(
    r"\b(sad|sorry|sorrow|unfortunately|tragic|grief|mourn|heartbroken|"
    r"regret|miss you|lonely|weep|tears|lament|forgive me)\b",
    re.I,
)
_TERRIFIED = re.compile(
    r"\b(terrified|petrified|horrified|panic|horror|nightmare|"
    r"run for your life|screaming in fear)\b",
    re.I,
)
_EXCITED = re.compile(
    r"\b(amazing|awesome|incredible|fantastic|thrilled|ecstatic|"
    r"can'?t wait|let'?s go|woohoo|yes!)\b",
    re.I,
)
_CHEERFUL = re.compile(
    r"\b(happy|glad|great news|wonderful|delight|pleased|congrats|"
    r"congratulations|joy|blessed|smile)\b",
    re.I,
)
_FRIENDLY = re.compile(
    r"\b(hello|hi there|good (morning|afternoon|evening)|thanks|"
    r"thank you|you'?re welcome|happy to help|of course|my friend|"
    r"dear (child|friend|son|daughter))\b",
    re.I,
)
_WHISPER = re.compile(
    r"\b(whisper|quietly|secret|between us|don'?t tell|confidential|"
    r"lean in|softly)\b",
    re.I,
)
_SHOUT = re.compile(
    r"\b(watch out|look out|stop right there|emergency|alert|"
    r"everybody down|fire!)\b",
    re.I,
)
_CALM_SACRED = re.compile(
    r"\b(bless|prayer|pray|lord|amen|peace|grace|mercy|scripture|"
    r"gospel|soul|spirit|faith|thou|thee|thy)\b",
    re.I,
)

# Personality tone/description → preferred base style
_TONE_BIAS = {
    "poetic": "default",
    "dramatic": "default",
    "formal": "default",
    "calm": "default",
    "gentle": "friendly",
    "warm": "friendly",
    "friendly": "friendly",
    "nurturing": "friendly",
    "spiritual": "default",
    "wise": "default",
    "humorous": "cheerful",
    "playful": "cheerful",
    "cheerful": "cheerful",
    "excited": "excited",
    "angry": "angry",
    "sad": "sad",
    "serious": "default",
    "professional": "default",
    "empathetic": "friendly",
}


def split_sentences(text: str) -> List[str]:
    text = (text or "").strip()
    if not text:
        return []
    parts = [p.strip() for p in _SENTENCE_RE.split(text) if p and p.strip()]
    return parts or [text]


def bias_from_personality_tone(tone: Optional[str], style: Optional[str] = None) -> str:
    """Map personality traits.tone / traits.style to a mild OpenVoice base."""
    blob = f"{tone or ''} {style or ''}".strip().lower()
    if not blob:
        return "default"
    for key, value in _TONE_BIAS.items():
        if key in blob:
            return value
    return "default"


def _style_from_keywords(sentence: str) -> Tuple[Optional[str], float]:
    """Return (style, confidence 0..1) from lexical cues."""
    if _WHISPER.search(sentence):
        return "whispering", 0.95
    if _SHOUT.search(sentence):
        return "shouting", 0.95
    if _TERRIFIED.search(sentence):
        return "terrified", 0.9
    if _ANGRY.search(sentence):
        return "angry", 0.85
    if _SAD.search(sentence):
        return "sad", 0.8
    if _EXCITED.search(sentence):
        return "excited", 0.75
    if _CHEERFUL.search(sentence):
        return "cheerful", 0.7
    if _FRIENDLY.search(sentence):
        return "friendly", 0.65
    if _CALM_SACRED.search(sentence):
        return "default", 0.6
    # ALL CAPS shouting — only if mostly letters
    letters = [c for c in sentence if c.isalpha()]
    if letters and sum(1 for c in letters if c.isupper()) / len(letters) > 0.8 and len(letters) > 10:
        return "shouting", 0.7
    return None, 0.0


def _style_from_vader(sentence: str) -> Tuple[str, float]:
    try:
        from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

        scores = SentimentIntensityAnalyzer().polarity_scores(sentence)
        compound = scores.get("compound", 0.0)
        # Higher thresholds → fewer random flips to extreme styles
        # Keep "excited" rare — everyday positive chat should stay cheerful/friendly
        if compound >= 0.75 and scores.get("pos", 0) > 0.5:
            return "excited", min(1.0, abs(compound))
        if compound >= 0.35:
            return "cheerful", abs(compound)
        if compound <= -0.65:
            if scores.get("neg", 0) > 0.55:
                return "angry", abs(compound)
            return "sad", abs(compound)
        if compound <= -0.35:
            return "sad", abs(compound)
        return "default", 0.3
    except Exception:
        return "default", 0.2


def detect_style(
    sentence: str,
    fallback: str = "default",
    previous: Optional[str] = None,
) -> str:
    """Detect a single OpenVoice style for one sentence/utterance."""
    if not sentence or not sentence.strip():
        return fallback if fallback in OPENVOICE_STYLES else "default"

    tagged = _TAG_RE.match(sentence)
    if tagged:
        return tagged.group(1).lower()

    keyed, key_conf = _style_from_keywords(sentence)
    vader_style, vader_conf = _style_from_vader(sentence)

    # Prefer strong keyword hits; otherwise VADER; mild fallback when weak
    if keyed and key_conf >= 0.65:
        candidate = keyed
        confidence = key_conf
    elif vader_conf >= 0.5:
        candidate = vader_style
        confidence = vader_conf
    else:
        candidate = fallback if fallback in OPENVOICE_STYLES else "default"
        confidence = 0.25

    # Soft punctuation nudges only — never force "excited" from a lone !
    if confidence < 0.45:
        if sentence.rstrip().endswith("?"):
            candidate = "friendly"
        elif sentence.rstrip().endswith("!") and candidate in ("default", "friendly"):
            candidate = "cheerful"

    # Light sticky bias: only hold extreme styles briefly unless reinforced
    if previous and previous in OPENVOICE_STYLES and candidate != previous:
        if previous in _EXTREME_STYLES and candidate in _MILD_STYLES and confidence < 0.4:
            # Drop extremes quickly when the next sentence is calm
            return candidate
        if previous in _MILD_STYLES and candidate in _EXTREME_STYLES and confidence < 0.8:
            return previous

    return candidate if candidate in OPENVOICE_STYLES else "default"


def strip_emotion_tag(sentence: str) -> str:
    return _TAG_RE.sub("", sentence or "", count=1).strip()


def _merge_adjacent(planned: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    if not planned:
        return planned
    merged: List[Tuple[str, str]] = [planned[0]]
    for style, text in planned[1:]:
        prev_style, prev_text = merged[-1]
        if style == prev_style:
            merged[-1] = (prev_style, f"{prev_text} {text}".strip())
        else:
            merged.append((style, text))
    return merged


def plan_styles(
    text: str,
    fallback: str = "default",
    max_segments: int = 8,
    personality_tone: Optional[str] = None,
    personality_style: Optional[str] = None,
) -> List[Tuple[str, str]]:
    """
    Split text into (style, sentence) segments for dynamic TTS.

    Applies personality tone bias, sticky detection, and merges adjacent
    same-style chunks so playback stays voice-consistent.
    """
    base = bias_from_personality_tone(personality_tone, personality_style)
    if fallback in OPENVOICE_STYLES and fallback != "default":
        # Explicit caller fallback wins over personality bias
        base = fallback
    elif base in OPENVOICE_STYLES:
        fallback = base

    sentences = split_sentences(text)
    planned: List[Tuple[str, str]] = []
    previous: Optional[str] = None
    for sentence in sentences:
        style = detect_style(sentence, fallback=fallback, previous=previous)
        clean = strip_emotion_tag(sentence)
        if not clean:
            continue
        planned.append((style, clean))
        previous = style

    if not planned:
        fb = fallback if fallback in OPENVOICE_STYLES else "default"
        return [(fb, (text or "").strip())]

    planned = _merge_adjacent(planned)

    # Only collapse tiny replies (one short sentence) to a single style
    total_chars = sum(len(t) for _, t in planned)
    if len(planned) == 1 or (len(planned) <= 2 and total_chars < 100):
        dom = dominant_style_from_plan(planned, fallback)
        # Prefer mild over accidental "excited" for short smalltalk
        if dom == "excited" and total_chars < 160:
            dom = "cheerful"
        return [(dom, " ".join(t for _, t in planned))]

    # Longer replies: keep per-sentence variation (voice-lock keeps identity)
    if len(planned) > max_segments:
        head = list(planned[: max_segments - 1])
        tail_style = planned[max_segments - 1][0]
        tail_text = " ".join(s for _, s in planned[max_segments - 1 :])
        head.append((tail_style, tail_text))
        return _merge_adjacent(head)
    return planned


def dominant_style_from_plan(
    planned: List[Tuple[str, str]], fallback: str = "default"
) -> str:
    if not planned:
        return fallback if fallback in OPENVOICE_STYLES else "default"
    # Weight by character length so long calm sentences beat a short "Wow!"
    weights = {}
    for style, text in planned:
        weights[style] = weights.get(style, 0) + max(1, len(text))
    return max(weights.items(), key=lambda kv: kv[1])[0]


def dominant_style(text: str, fallback: str = "cheerful") -> str:
    """Single overall style for an utterance (length-weighted vote)."""
    planned = plan_styles(text, fallback=fallback, max_segments=20)
    return dominant_style_from_plan(planned, fallback=fallback)

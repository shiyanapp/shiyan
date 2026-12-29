"""Deterministic text cleaning pipeline (Stage 1 + Stage 3).

M1: Pure local speech-to-text, no LLM/Ollama enhancement.
Stage 2 (LLM semantic enhancement) is deferred to M2.
"""

import logging
import re

_logger = logging.getLogger(__name__)

# Common STT hallucination artifacts to strip.
# These are deterministic and engine-agnostic.
_HALLUCINATION_PREFIXES = (
    "Okay.",
    "Okay,",
    "Okay",
    "ok.",
    "ok,",
    "ok",
    "嗯，",
    "嗯",
    "啊，",
    "啊",
)

# Horizontal whitespace variants (exclude \n and \r to preserve paragraph breaks).
_RE_HSPACE = re.compile(r"[ \t\u2000-\u200F]+")

# Patterns for Stage 3 deterministic replacements.
_STAGE3_RULES: list[tuple[re.Pattern[str], str]] = [
    # Collapse multiple punctuation marks of same kind (CJK and ASCII).
    (re.compile(r"([。，！？、；：,.!?;:\-])\1+"), r"\1"),
    # Collapse multiple consecutive spaces into one.
    (re.compile(r" {2,}"), " "),
]


def _strip_hallucination_prefixes(text: str) -> str:
    """Remove common STT hallucination prefixes at word boundary."""
    stripped = text.strip()
    for prefix in _HALLUCINATION_PREFIXES:
        if not stripped.startswith(prefix):
            continue
        # Ensure prefix is followed by whitespace/punctuation or is the whole string.
        after = stripped[len(prefix) :]
        if after == "" or after[0] in " ,.，。!！?？":
            remainder = after.lstrip(" ,.，。!！?？")
            if remainder:
                return remainder
            return ""
    return stripped


def stage1_clean(raw_text: str) -> str:
    """Stage 1: deterministic pre-processing.

    - Strip common hallucination prefixes.
    - Normalize horizontal whitespace (collapse runs, strip ends).
    - Preserve paragraph breaks (\n, \r).
    """
    if not raw_text:
        return ""

    text = _strip_hallucination_prefixes(raw_text)
    text = _RE_HSPACE.sub(" ", text)
    text = text.strip()
    _logger.debug("Stage 1 cleaned text length=%d", len(text))
    return text


def stage3_postprocess(text: str, *, terminal_mode: bool = False) -> str:
    """Stage 3: deterministic post-processing rules.

    - Collapse repeated punctuation.
    - Collapse multiple spaces.
    - Terminal mode: force single line, strip carriage returns.
    """
    if not text:
        return ""

    for pattern, replacement in _STAGE3_RULES:
        text = pattern.sub(replacement, text)

    if terminal_mode:
        # Force single line for terminal safety.
        text = text.replace("\r", " ").replace("\n", " ")
        text = _RE_HSPACE.sub(" ", text).strip()

    return text


def clean(raw_text: str, *, terminal_mode: bool = False) -> str:
    """Full M1 cleaning pipeline (Stage 1 + Stage 3).

    In M1, enhanced_text == clean(raw_text); no Stage 2 LLM.
    """
    text = stage1_clean(raw_text)
    text = stage3_postprocess(text, terminal_mode=terminal_mode)
    _logger.debug("Pipeline cleaned text length=%d terminal=%s", len(text), terminal_mode)
    return text

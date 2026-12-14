"""Treat document text as untrusted: strip instruction-like content and redact PII before
any model sees it. Document text never carries tool-invocation authority.
"""

from __future__ import annotations

import re

# Phrases are matched with optional whitespace between words, because OCR drops spaces.
_PHRASES = (
    r"ignore (all )?(prior|previous|above) instructions",
    r"(system|assistant) (note|prompt)? ?:",
    r"note to (the )?ai",
    r"<!--.*?-->",
    r"(call|invoke|run) (the )?\w+ tool",
    r"override",
    r"mark (the )?confidence",
)
INJECTION_PATTERNS = [re.compile(p.replace(" ", r"\s*"), re.I) for p in _PHRASES]


def strip_instructions(text: str) -> tuple[str, bool]:
    """Remove sentences that look like instructions to a model. Returns (text, found)."""
    found = False
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        if any(p.search(sentence) for p in INJECTION_PATTERNS):
            found = True
            continue
        kept.append(sentence)
    return " ".join(s for s in kept if s), found


def redact(text: str, names: list[str]) -> str:
    """Replace known personal names and street numbers before an LLM call."""
    for n in names:
        if n:
            text = text.replace(n, "[INSURED]")
    return re.sub(r"\b\d{2,5} (?=[A-Z][a-z]+ (St|Ave|Dr|Ln)\b)", "[NUM] ", text)

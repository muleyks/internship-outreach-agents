"""Check that a quote really is in the text it claims to come from.

This is a string comparison, not a model's opinion, so an invented quote cannot talk its way past.
It proves that the words exist. Whether they support the claim is the auditor's job.
"""

from __future__ import annotations

import re

# Shorter quotes, such as "the grid", are in almost every text and prove nothing.
MIN_QUOTE = 20

# A word with a digit in it, such as 0.29%, N163 or 2024.
_NUMBER = re.compile(r"\w*\d(?:[\w.,]*\w)?")

# No sentence ends like this, for example "the ablation showed the".
_CUT_END = re.compile(
    r"(?:[,;:(]|\b(?:a|an|the|and|or|of|to|in|on|at|by|for|from|with|that|which|its|their))$",
    re.IGNORECASE,
)

_TYPOGRAPHY = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def _plain(text: str) -> str:
    """Ignore line breaks and curly quotes. Every word still has to match."""
    return " ".join(text.translate(_TYPOGRAPHY).split())


def quote_problem(quote: str, text: str) -> str | None:
    """Return what is wrong with the quote, or None if it is fine."""
    quote = _plain(quote)
    if len(quote) < MIN_QUOTE:
        return f"the quote is shorter than {MIN_QUOTE} characters"
    if quote not in _plain(text):
        return "the quote is not in the source word for word"
    return None


def support_problem(statement: str, quote: str) -> str | None:
    """Return a visible sign that the quote does not support the statement, or None.

    Code can catch cut-off quotes and changed numbers or model names. Judging the meaning is the
    auditor's job.
    """
    if re.match(r"[,;:.)]", quote.strip()) or _CUT_END.search(quote.strip()):
        return "the quote is cut off in the middle of a sentence"
    if missing := missing_numbers(statement, quote):
        return f"the quote does not contain {', '.join(missing)}"
    return None


def missing_numbers(statement: str, evidence: str) -> list[str]:
    """Numbers and model names in the statement that the evidence does not have."""
    return sorted(set(_NUMBER.findall(statement)) - set(_NUMBER.findall(evidence)))

"""Check that a quote really is in the text it claims to come from.

This is a string comparison, not a model's opinion, so an invented quote cannot talk its way past.
It proves that the words exist. Whether they support the claim is the auditor's job.
"""

from __future__ import annotations

# Shorter quotes, such as "the grid", are in almost every text and prove nothing.
MIN_QUOTE = 20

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

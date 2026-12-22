"""Line-level quality filters for resumes.

Two kinds of text that appear in real resumes are not facts about the
candidate and must never be promoted to sections, claims or questions:

* unfilled template placeholders ("Email address here", "Bullet point of
  transferable skills..."), and
* career-centre formatting notes printed below sample resumes ("RESUME
  FORMATTING NOTES: ...").

Both filters are conservative and only drop whole lines (or a trailing block of
notes), so a quote used as evidence still occurs in the raw document text. Each
filter records a warning so the reader can see that something was ignored.
"""
from __future__ import annotations

import re

from . import names

# A trailing block of advice to the candidate, usually printed on sample
# resumes from a university career centre. Everything from this line to the end
# of the document is instructions, not resume content.
TRAILING_NOTES = re.compile(
    r"^(?:resume\s+)?(?:formatting|writing|resume|career\s+cent(?:er|re)|formatting\s+and\s+writing)"
    r"\s+(?:notes?|tips?|guidelines?)\b",
    re.IGNORECASE,
)
# Some samples put the notes under a bare "NOTES:" heading at the bottom.
_BARE_NOTES = re.compile(r"^(?:resume\s+)?notes\s*:?\s*$", re.IGNORECASE)


def is_boilerplate(text: str) -> bool:
    stripped = re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()
    return bool(TRAILING_NOTES.match(stripped) or _BARE_NOTES.match(stripped))


def clean_lines(lines: list, warnings: list[str]) -> list:
    """Drop template placeholders and trailing formatting notes from lines."""
    placeholders = [line for line in lines if names.is_placeholder(line.text)]
    if placeholders:
        first = placeholders[0].text.strip()
        warnings.append(
            "ignored %d template placeholder line(s), for example %r; "
            "the document looks like an unfilled template" % (len(placeholders), first[:80])
        )
        lines = [line for line in lines if not names.is_placeholder(line.text)]

    for index, line in enumerate(lines):
        if is_boilerplate(line.text):
            dropped = len(lines) - index
            warnings.append(
                "ignored %d trailing line(s) of resume-formatting notes starting at %r"
                % (dropped, line.text.strip()[:80])
            )
            lines = lines[:index]
            break
    return lines

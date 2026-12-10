"""D-101 (1): plain checks of the date a researcher types for an incident. Warnings only, never blocking.

The year in the date drives the identity check and the relevance score, so a wrong or doubled year quietly pushes the
right sources down. These checks catch what can be seen from the text alone: two different years that are not a range,
a year in the future, a month or day that cannot exist. A date that is valid but wrong (e.g. 2018/11/08 for an event of
2018-01-13) cannot be caught here; the researcher still has to compare it with the sources.
"""
from __future__ import annotations

import datetime as dt
import re

YEAR = re.compile(r"\b(1[89]\d\d|20\d\d)\b")
# words or marks that make two years a range ("2020-2025", "2017 to 2018", "2019 – 2020", "between 2016 and 2017")
RANGE = re.compile(r"(\bto\b|\bthrough\b|\buntil\b|\btill\b|\band\b|\bbetween\b|[-–—~]|至|到)", re.I)


def _valid(y: int, m: int, d: int) -> bool:
    try:
        dt.date(y, m, d)
        return True
    except ValueError:
        return False


def date_problems(text: str, today: dt.date | None = None) -> list[str]:
    """Warnings about one date text (English; the interface translates the fixed phrases it knows)."""
    t = (text or "").strip()
    if not t:
        return []
    today = today or dt.date.today()
    out: list[str] = []
    years = YEAR.findall(t)
    distinct = list(dict.fromkeys(years))
    if len(distinct) >= 2:
        # two different years with nothing between them that reads as a range: probably one of them is wrong
        between = t[t.find(distinct[0]) + 4:t.rfind(distinct[-1])]
        if not RANGE.search(between):
            out.append(f"two different years ({', '.join(distinct)}) and no range between them: which one is meant?")
    future = sorted({y for y in distinct if int(y) > today.year})
    if future:
        out.append(f"year {', '.join(future)} is in the future")
    for m in re.finditer(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", t):
        if not _valid(int(m[1]), int(m[2]), int(m[3])):
            out.append(f"'{m[0]}' is not a real date (year-month-day)")
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", t):
        mo, d, y = int(m[1]), int(m[2]), int(m[3])
        if not _valid(y, mo, d) and not _valid(y, d, mo):
            out.append(f"'{m[0]}' is not a real date (month/day/year)")
    return out


def replace_year(date_text: str, new_year: str) -> tuple[str, bool]:
    """The researcher chose another year on the identity question. When the date holds exactly one year, that year is
    replaced (4/7/2021 → 4/7/2017) so the case never carries two contradicting years; otherwise the year is added as
    before. Returns (new text, replaced?)."""
    t = (date_text or "").strip()
    if new_year in t:
        return t, False
    years = list(dict.fromkeys(YEAR.findall(t)))
    if len(years) == 1:
        return re.sub(rf"\b{years[0]}\b", new_year, t), True
    return f"{t} {new_year}".strip(), False

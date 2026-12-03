"""Неточные даты, как они встречаются в архивах.

Поддерживаемые записи (регистр не важен):
    1890            05.1890         12.05.1890      1890-05-12      1890-05
    ок. 1890 / ~1890 / около 1890 / abt 1890        — примерно
    до 1890 / bef 1890                              — не позже
    после 1890 / aft 1890                           — не раньше
    1890-1895 / 1890–1895 / между 1890 и 1895       — интервал

parse() возвращает FuzzyDate или None для пустой строки и бросает ValueError
для нераспознанной. Хранится исходный текст (как ввёл человек) и ключ
сортировки (sort_key), чтобы упорядочивать людей и фото.
"""
import re
from dataclasses import dataclass
from datetime import date

MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
              "августа", "сентября", "октября", "ноября", "декабря"]
MONTHS_NOM = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль",
              "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]

QUALIFIERS = {
    "about": (r"(?:ок(?:оло|\.)?|~|abt\.?|about|circa|ca\.?|c\.|прим(?:ерно|\.)?)\s*", "ок."),
    "before": (r"(?:до|не позднее|bef\.?|before)\s+", "до"),
    "after": (r"(?:после|не ранее|aft\.?|after)\s+", "после"),
}
GEDCOM_QUAL = {"about": "ABT", "before": "BEF", "after": "AFT"}
GEDCOM_MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


@dataclass(frozen=True)
class FuzzyDate:
    year: int
    month: int | None = None
    day: int | None = None
    qualifier: str = ""          # "", about, before, after, range
    year_to: int | None = None   # для интервала

    @property
    def sort_key(self) -> int:
        """YYYYMMDD; неизвестные месяц/день — нули."""
        return self.year * 10000 + (self.month or 0) * 100 + (self.day or 0)

    def display(self) -> str:
        if self.qualifier == "range":
            return f"{self.year}–{self.year_to}"
        if self.day:
            core = f"{self.day} {MONTHS_GEN[self.month - 1]} {self.year}"
        elif self.month:
            core = f"{MONTHS_NOM[self.month - 1]} {self.year}"
        else:
            core = str(self.year)
        prefix = {"about": "ок. ", "before": "до ", "after": "после "}.get(self.qualifier, "")
        return prefix + core

    def gedcom(self) -> str:
        if self.qualifier == "range":
            return f"BET {self.year} AND {self.year_to}"
        parts = []
        if self.day:
            parts.append(str(self.day))
        if self.month:
            parts.append(GEDCOM_MONTHS[self.month - 1])
        parts.append(str(self.year))
        core = " ".join(parts)
        q = GEDCOM_QUAL.get(self.qualifier)
        return f"{q} {core}" if q else core

    def short_year(self) -> str:
        prefix = "~" if self.qualifier == "about" else ("<" if self.qualifier == "before" else
                                                        (">" if self.qualifier == "after" else ""))
        return f"{prefix}{self.year}"


def _check(year, month=None, day=None):
    if not 1 <= year <= 2200:
        raise ValueError("год вне диапазона")
    if month is not None and not 1 <= month <= 12:
        raise ValueError("месяц должен быть от 1 до 12")
    if day is not None:
        date(year, month, day)  # бросит ValueError на 31.02


def _parse_core(text: str):
    if m := re.fullmatch(r"(\d{4})", text):
        return int(m[1]), None, None
    if m := re.fullmatch(r"(\d{1,2})[./](\d{4})", text):
        return int(m[2]), int(m[1]), None
    if m := re.fullmatch(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", text):
        return int(m[3]), int(m[2]), int(m[1])
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text):
        return int(m[1]), int(m[2]), int(m[3])
    if m := re.fullmatch(r"(\d{4})-(\d{2})", text):
        return int(m[1]), int(m[2]), None
    # «12 мая 1890», «май 1890»
    if m := re.fullmatch(r"(?:(\d{1,2})\s+)?([а-яё]+)\s+(\d{4})(?:\s*г\.?)?", text):
        word = m[2]
        for i, (gen, nom) in enumerate(zip(MONTHS_GEN, MONTHS_NOM)):
            if word in (gen, nom) or (len(word) >= 3 and gen.startswith(word)):
                return int(m[3]), i + 1, int(m[1]) if m[1] else None
    raise ValueError("не удалось распознать дату")


def parse(text) -> FuzzyDate | None:
    if text is None:
        return None
    s = str(text).strip().lower().replace("ё", "е") if not isinstance(text, int) else str(text)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s*(?:г\.|гг\.|г|год)$", "", s)
    if not s:
        return None
    if m := re.fullmatch(r"(?:между\s+)?(\d{4})\s*(?:-|–|—|\.\.|и)\s*(\d{4})", s):
        a, b = int(m[1]), int(m[2])
        _check(a), _check(b)
        if b < a:
            raise ValueError("конец интервала раньше начала")
        return FuzzyDate(a, qualifier="range", year_to=b)
    m = re.fullmatch(r"bet\.?\s+(\d{4})\s+and\s+(\d{4})", s)
    if m:
        return FuzzyDate(int(m[1]), qualifier="range", year_to=int(m[2]))
    qualifier = ""
    for code, (pattern, _label) in QUALIFIERS.items():
        if m := re.match(pattern, s):
            qualifier, s = code, s[m.end():].strip()
            break
    year, month, day = _parse_core(s)
    _check(year, month, day)
    return FuzzyDate(year, month, day, qualifier)


def safe_parse(text):
    try:
        return parse(text)
    except ValueError:
        return None

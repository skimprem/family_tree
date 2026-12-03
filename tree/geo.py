"""Координаты мест: разбор того, что люди вставляют из карт и Википедии, и форматирование.

Понимает:
    48.4647, 35.0462              — Google / Яндекс Карты, OpenStreetMap
    48,4647 35,0462               — десятичная запятая (через пробел или «;»)
    48°27′53″N 35°02′46″E         — Википедия (англ.)
    48°27′53″ с. ш. 35°02′46″ в. д. — Википедия (рус.)
    N48.4647 E35.0462, 48.4647N 35.0462E, 48° 27.9' N 35° 2.8' E
"""
import re

PRECISIONS = [
    ("exact", "точно"),
    ("approx", "примерно"),
    ("region", "только район / область"),
]

_RU_HEMI = [(r"с\.?\s*ш\.?", "N"), (r"ю\.?\s*ш\.?", "S"), (r"в\.?\s*д\.?", "E"), (r"з\.?\s*д\.?", "W")]
_NUM = r"\d+(?:\.\d+)?"
_PART = (rf"([NSEW])?\s*([+-]?{_NUM})\s*"
         rf"(?:°\s*(?:({_NUM})\s*['′’]\s*)?(?:({_NUM})\s*(?:\"|″|”|'')\s*)?)?"
         rf"([NSEW])?")
_PAIR = re.compile(rf"\s*{_PART}(?:\s*[,;]\s*|\s+|(?<=[NSEW°′″'\"]))\s*{_PART}\s*")


def parse_coords(text):
    """Строка → (широта, долгота) или None для пустой строки. ValueError с понятным текстом."""
    s = str(text or "").strip()
    if not s:
        return None
    s = s.replace("−", "-").replace("–", "-")
    for pattern, letter in _RU_HEMI:
        s = re.sub(pattern, letter, s, flags=re.IGNORECASE)
    s = s.upper()
    if re.fullmatch(r"\s*[+-]?\d+,\d+\s*[;\s]\s*[+-]?\d+,\d+\s*", s):   # 48,46 35,04
        s = re.sub(r"(\d),(\d)", r"\1.\2", s)
    m = _PAIR.fullmatch(s)
    if not m:
        raise ValueError("Не удалось разобрать координаты. Пример: 48.4647, 35.0462")
    g = list(m.groups())
    if g[0] and g[4] and not g[5]:      # «N48.4647 E35.0462»: E — начало второй части
        g[5], g[4] = g[4], None
    a = _component(*g[0:5])
    b = _component(*g[5:10])
    if a[1] in "EW" and b[1] in "NS" and a[1] and b[1]:
        a, b = b, a
    if (a[1] and a[1] not in "NS") or (b[1] and b[1] not in "EW"):
        raise ValueError("Широта — N/S (с. ш./ю. ш.), долгота — E/W (в. д./з. д.)")
    lat, lon = a[0], b[0]
    if not -90 <= lat <= 90:
        raise ValueError("Широта должна быть от -90 до 90")
    if not -180 <= lon <= 180:
        raise ValueError("Долгота должна быть от -180 до 180")
    return round(lat, 6), round(lon, 6)


def _component(pre, number, minutes, seconds, post):
    hemi = pre or post or ""
    if pre and post and pre != post:
        raise ValueError("Буква полушария указана дважды по-разному")
    value = abs(float(number))
    for part, div in ((minutes, 60), (seconds, 3600)):
        if part is not None:
            if float(part) >= 60:
                raise ValueError("Минуты и секунды должны быть меньше 60")
            value += float(part) / div
    negative = number.startswith("-") or hemi in ("S", "W")
    if number.startswith("-") and hemi in ("S", "W"):
        raise ValueError("Минус и S/W вместе — непонятно, какое полушарие")
    return (-value if negative else value), hemi


def format_coords(lat, lon):
    """(48.4647, 35.0462) → «48.4647, 35.0462»."""
    if lat is None or lon is None:
        return ""
    return f"{_fmt(lat)}, {_fmt(lon)}"


def _fmt(x):
    return f"{x:.6f}".rstrip("0").rstrip(".")


def gedcom_lati(lat):
    return f"{'N' if lat >= 0 else 'S'}{_fmt(abs(lat))}"


def gedcom_long(lon):
    return f"{'E' if lon >= 0 else 'W'}{_fmt(abs(lon))}"

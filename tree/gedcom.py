"""Выгрузка в GEDCOM 5.5.1 — стандартный формат обмена генеалогическими данными
(открывается в MyHeritage, Gramps, GenoPro, Ancestry и т.д.)."""
from django.utils import timezone

from . import dates, geo
from .models import LifeEvent


def _date(text):
    d = dates.safe_parse(text)
    return d.gedcom() if d else (text or "")


def _period(start, end):
    """Период событий: FROM … TO … (без ABT/BEF внутри — так требует GEDCOM 5.5.1)."""
    a, b = dates.safe_parse(start), dates.safe_parse(end)
    core = lambda d: d.gedcom().split(" ", 1)[1] if d.qualifier in ("about", "before", "after") else d.gedcom()
    if a and b and "range" not in (a.qualifier, b.qualifier):
        return f"FROM {core(a)} TO {core(b)}"
    if a:
        return a.gedcom()
    if b:
        return f"TO {core(b)}" if b.qualifier != "range" else b.gedcom()
    return start or end


def _event(e):
    """Событие жизни: стандартный тег (RESI, EDUC, OCCU, EMIG, BAPM) или EVEN с TYPE."""
    tag = LifeEvent.GEDCOM_TAGS.get(e.kind)
    if tag:
        lines = [f"1 {tag} {e.title}".rstrip() if tag in ("EDUC", "OCCU") else f"1 {tag}"]
        if tag not in ("EDUC", "OCCU") and e.title:
            lines.append(f"2 TYPE {e.title}")
    else:
        lines = ["1 EVEN", f"2 TYPE {e.get_kind_display()}" + (f": {e.title}" if e.title else "")]
    if e.date or e.end_date:
        lines.append(f"2 DATE {_period(e.date, e.end_date)}")
    if e.place:
        lines += _plac(e.place)
    for i, chunk in enumerate(e.description.splitlines()):
        lines.append(f"{'2 NOTE' if i == 0 else '3 CONT'} {chunk}".rstrip())
    return lines


def _plac(place):
    """PLAC: название, уточнение; оригинал — вариантом ROMN (GEDCOM 5.5.1 допускает варианты названия)."""
    lines = [f"2 PLAC {place.label}"]
    if place.orig_name and place.orig_name != place.name:
        lines += [f"3 ROMN {place.orig_name}", f"4 TYPE {place.get_orig_lang_display() or 'original'}"]
    if place.has_coords:
        lines += ["3 MAP", f"4 LATI {geo.gedcom_lati(place.lat)}", f"4 LONG {geo.gedcom_long(place.lon)}"]
    return lines


def export(family) -> str:
    lines = ["0 HEAD", "1 SOUR FAMILY_TREE", "2 NAME Family Tree", "1 GEDC", "2 VERS 5.5.1",
             "2 FORM LINEAGE-LINKED", "1 CHAR UTF-8", f"1 DATE {timezone.localdate():%d %b %Y}".upper()]
    people = list(family.people.select_related("birth_place", "death_place", "burial_place"))
    events = {}
    for e in family.life_events.select_related("place"):
        events.setdefault(e.person_id, []).append(e)
    ids = {p.pk: f"@I{p.pk}@" for p in people}
    # Семьи GEDCOM (FAM) = союзы + пары родителей детей, у которых союз не записан
    fams = {}
    for u in family.partnerships.select_related("person1", "person2", "start_place"):
        a, b = u.person1, u.person2
        husb, wife = (a, b) if a.gender != "F" else (b, a)
        fams[frozenset((a.pk, b.pk))] = {"husb": husb.pk, "wife": wife.pk, "union": u, "children": []}
    for p in people:
        if not (p.father_id or p.mother_id):
            continue
        key = frozenset(x for x in (p.father_id, p.mother_id) if x)
        fam = fams.setdefault(key, {"husb": p.father_id, "wife": p.mother_id, "union": None, "children": []})
        fam["children"].append(p.pk)
    fam_ids = {k: f"@F{i}@" for i, k in enumerate(fams, 1)}

    for p in people:
        lines.append(f"0 {ids[p.pk]} INDI")
        surname = p.maiden_name or p.last_name
        given = " ".join(x for x in (p.first_name, p.middle_name) if x)
        lines.append(f"1 NAME {given} /{surname}/".strip())
        if p.first_name:
            lines.append(f"2 GIVN {given}")
        if surname:
            lines.append(f"2 SURN {surname}")
        if p.maiden_name and p.last_name and p.maiden_name != p.last_name:
            lines += [f"1 NAME {given} /{p.last_name}/", "2 TYPE married"]
        if p.orig_full_name:
            o_sur = p.orig_maiden_name or p.orig_last_name
            o_given = " ".join(x for x in (p.orig_first_name, p.orig_middle_name) if x)
            lines += [f"1 NAME {o_given} /{o_sur}/".strip(), "2 TYPE aka",
                      f"2 NOTE Написание в оригинале ({p.get_orig_lang_display()})"]
        lines.append(f"1 SEX {p.gender}")
        if p.birth_date or p.birth_place:
            lines.append("1 BIRT")
            if p.birth_date:
                lines.append(f"2 DATE {_date(p.birth_date)}")
            if p.birth_place:
                lines += _plac(p.birth_place)
        if p.death_date or p.death_place or not p.is_living:
            if p.death_date or p.death_place:
                lines.append("1 DEAT")
                if p.death_date:
                    lines.append(f"2 DATE {_date(p.death_date)}")
                if p.death_place:
                    lines += _plac(p.death_place)
        if p.burial_place:
            lines += ["1 BURI", *_plac(p.burial_place)]
        if p.occupation:
            lines.append(f"1 OCCU {p.occupation}")
        for e in events.get(p.pk, []):
            lines += _event(e)
        if p.bio:
            for i, chunk in enumerate(p.bio.splitlines() or [""]):
                lines.append(f"{'1 NOTE' if i == 0 else '2 CONT'} {chunk}".rstrip())
        for k, fid in fam_ids.items():
            fam = fams[k]
            if p.pk in (fam["husb"], fam["wife"]):
                lines.append(f"1 FAMS {fid}")
            if p.pk in fam["children"]:
                lines.append(f"1 FAMC {fid}")
    for k, fid in fam_ids.items():
        fam = fams[k]
        lines.append(f"0 {fid} FAM")
        if fam["husb"]:
            lines.append(f"1 HUSB {ids[fam['husb']]}")
        if fam["wife"]:
            lines.append(f"1 WIFE {ids[fam['wife']]}")
        for c in fam["children"]:
            lines.append(f"1 CHIL {ids[c]}")
        u = fam["union"]
        if u and (u.start_date or u.start_place or u.kind == "marriage"):
            lines.append("1 MARR")
            if u.start_date:
                lines.append(f"2 DATE {_date(u.start_date)}")
            if u.start_place:
                lines += _plac(u.start_place)
        if u and (u.divorced or u.end_date):
            lines.append("1 DIV")
            if u.end_date:
                lines.append(f"2 DATE {_date(u.end_date)}")
    lines.append("0 TRLR")
    return "\n".join(lines) + "\n"

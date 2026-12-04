"""Поиск человека во внешних архивах и базах: ссылки с подставленными ФИО и годом.

Сайты не опрашиваются с сервера: у них нет открытого API, многие закрыты капчей, а данные семьи
не должны уходить на чужие сайты без ведома человека. Ссылку открывает сам пользователь в своём браузере.

У архива есть build(q) -> URL с подставленным запросом, если сайт понимает запрос в адресе
(проверено на 12.2026), иначе — только страница поиска и подсказка, что ввести.
"""
from dataclasses import dataclass, field
from urllib.parse import quote, urlencode

from . import dates


@dataclass(frozen=True)
class Query:
    last: str
    first: str = ""
    middle: str = ""
    year: int | None = None        # год рождения, если известен точно
    year_from: int | None = None   # диапазон для неточной даты
    year_to: int | None = None

    @property
    def fio(self):
        return " ".join(x for x in (self.last, self.first, self.middle) if x)

    @property
    def fi(self):
        return " ".join(x for x in (self.last, self.first) if x)


@dataclass(frozen=True)
class Archive:
    key: str
    name: str
    group: str
    about: str
    page: str                      # страница поиска
    build: object = None           # Query -> URL; None — запрос в адресе сайт не принимает
    hint: str = "fio"              # что вводить вручную: fio / fi / last


def _q(params):
    return urlencode({k: v for k, v in params.items() if v not in (None, "")}, quote_via=quote)


GROUPS = [
    ("ww2", "Великая Отечественная война"),
    ("ww1", "Первая мировая война"),
    ("repr", "Репрессии, раскулачивание, ГУЛАГ"),
    ("camps", "Плен, концлагеря, Холокост"),
    ("gen", "Генеалогические базы, метрические книги"),
    ("graves", "Захоронения"),
    ("web", "Поиск в интернете"),
]
GROUP_NAMES = dict(GROUPS)

_LIST = [
    # --- ВОВ ---
    Archive("pamyat", "Память народа", "ww2",
            "Сводный поиск Минобороны: потери, награды, призыв, госпитали, плен",
            "https://pamyat-naroda.ru/heroes/",
            lambda q: "https://pamyat-naroda.ru/heroes/?" + _q(
                {"last_name": q.last, "first_name": q.first, "middle_name": q.middle})),
    Archive("obd", "ОБД «Мемориал»", "ww2",
            "Погибшие и пропавшие без вести: донесения о потерях, захоронения, книги памяти",
            "https://obd-memorial.ru/html/search.htm",
            lambda q: "https://obd-memorial.ru/html/search.htm?" + _q(
                {"f": q.last, "n": q.first, "s": q.middle, "y": q.year or "", "r": ""})),
    Archive("podvig", "Подвиг народа", "ww2", "Награды: наградные листы, приказы, картотека",
            "https://podvignaroda.ru/?#tab=navPeople_search"),
    Archive("moypolk", "Бессмертный полк", "ww2", "Истории ветеранов, которые прислали родственники",
            "https://www.moypolk.ru/search",
            lambda q: "https://www.moypolk.ru/search?" + _q({"s": q.fio})),
    Archive("doroga", "Дорога памяти", "ww2", "Фото и сведения об участниках войны (музей Минобороны)",
            "https://1418museum.ru/heroes/",
            lambda q: "https://1418museum.ru/search/?" + _q({"q": q.fio})),
    Archive("blokada", "Блокада. Книга памяти", "ww2", "Погибшие в блокадном Ленинграде (РНБ)",
            "https://visz.nlr.ru/blockade/", hint="last"),
    # --- Первая мировая ---
    Archive("gwar", "Памяти героев Великой войны", "ww1",
            "Потери, награды, плен, госпитали 1914–1918",
            "https://gwar.mil.ru/heroes/",
            lambda q: "https://gwar.mil.ru/heroes/?" + _q(
                {"last_name": q.last, "first_name": q.first, "middle_name": q.middle})),
    # --- Репрессии ---
    Archive("memsearch", "Memsearch: базы «Мемориала»", "repr",
            "Сразу по двум десяткам баз: «Жертвы политического террора», «Открытый список», Бутово, "
            "Левашово, Сандармох, «Сталинские списки», воспоминания о ГУЛАГе",
            "https://www.memsearch.org/ru",
            lambda q: "https://www.memsearch.org/ru/search?" + _q({"query": q.fio})),
    Archive("openlist", "Открытый список", "repr",
            "Жертвы политических репрессий в СССР, 3,3 млн записей",
            "https://ru.openlist.wiki/",
            lambda q: "https://ru.openlist.wiki/index.php?" + _q({"search": q.fio, "fulltext": "1"})),
    Archive("barak", "Бессмертный барак", "repr", "Истории репрессированных, расстрельные списки, книги памяти",
            "https://bessmertnybarak.com/search/",
            lambda q: "https://bessmertnybarak.com/search/#" + _q({"query": q.fio, "section": "stories"})),
    Archive("vozvr", "Возвращённые имена", "repr", "Книги памяти репрессированных по регионам (РНБ)",
            "https://visz.nlr.ru/person/", hint="last"),
    Archive("posledniy", "Последний адрес", "repr", "Таблички и биографии по адресам, где жили репрессированные",
            "https://www.poslednyadres.ru/", hint="fi"),
    Archive("reabit", "Реабилитированные историей (Украина)", "repr",
            "Национальный банк репрессированных Украины", "https://www.reabit.org.ua/nbr/"),
    # --- Плен, лагеря, Холокост ---
    Archive("arolsen", "Arolsen Archives", "camps",
            "Немецкие документы о узниках концлагерей, остарбайтерах, перемещённых лицах",
            "https://collections.arolsen-archives.org/en/search", hint="fi"),
    Archive("yadvashem", "Яд Вашем", "camps", "Центральная база имён жертв Холокоста",
            "https://collections.yadvashem.org/en/names",
            lambda q: "https://collections.yadvashem.org/en/names/search-results-names?" + _q(
                {"page": "1", "gn_last_name": q.last, "gn_first_name": q.first})),
    # --- Генеалогия ---
    Archive("familysearch", "FamilySearch", "gen",
            "Метрические книги, переписи, ревизские сказки; нужна бесплатная регистрация",
            "https://www.familysearch.org/search/",
            lambda q: "https://www.familysearch.org/search/record/results?" + _q(
                {"q.surname": q.last, "q.givenName": q.first,
                 "q.birthLikeDate.from": q.year_from or "", "q.birthLikeDate.to": q.year_to or ""})),
    Archive("yandex_archive", "Яндекс: поиск по архивам", "gen",
            "Распознанные рукописные метрические книги и исповедные ведомости",
            "https://yandex.ru/archive", hint="fio"),
    Archive("geni", "Geni", "gen", "Общее мировое древо",
            "https://www.geni.com/search",
            lambda q: "https://www.geni.com/search?" + _q({"search_type": "people", "names": f"{q.first} {q.last}"})),
    Archive("myheritage", "MyHeritage", "gen", "Древа и записи, в т. ч. «Солдатские мемориалы»",
            "https://www.myheritage.com/research", hint="fi"),
    Archive("ancestry", "Ancestry", "gen", "Крупнейшая платная база, много эмиграционных записей",
            "https://www.ancestry.com/search/",
            lambda q: "https://www.ancestry.com/search/?" + _q(
                {"name": f"{q.first}_{q.last}", "birth": q.year or ""})),
    Archive("vgd", "Всероссийское генеалогическое древо", "gen",
            "Форум: ветки по фамилиям и сёлам, там часто знают о родственниках",
            "https://forum.vgd.ru/",
            lambda q: "https://yandex.ru/search/?" + _q({"text": f"site:vgd.ru {q.last}"})),
    Archive("jewishgen", "JewishGen", "gen", "Еврейская генеалогия: метрики, списки, кладбища",
            "https://www.jewishgen.org/databases/all/", hint="fi"),
    # --- Захоронения ---
    Archive("findagrave", "Find a Grave", "graves", "Могилы по всему миру, больше всего — за рубежом",
            "https://www.findagrave.com/",
            lambda q: "https://www.findagrave.com/memorial/search?" + _q(
                {"firstname": q.first, "lastname": q.last, "birthyear": q.year or ""})),
    Archive("billiongraves", "BillionGraves", "graves", "Фотографии надгробий с распознанными надписями",
            "https://billiongraves.com/", hint="fi"),
    # --- Интернет ---
    Archive("yandex", "Яндекс", "web", "Точная фраза: книги памяти районов, сайты школ и музеев, форумы",
            "https://yandex.ru/",
            lambda q: "https://yandex.ru/search/?" + _q({"text": f'"{q.fio}"'})),
    Archive("google", "Google", "web", "То же в Google",
            "https://www.google.com/",
            lambda q: "https://www.google.com/search?" + _q({"q": f'"{q.fio}"'})),
]
ARCHIVES = {a.key: a for a in _LIST}
ARCHIVE_CHOICES = [("", "—")] + [(a.key, a.name) for a in _LIST] + [("other", "Другое")]


def name_variants(person):
    """Как человек мог быть записан: основное написание, фамилия при рождении, оригинал, «Другие написания».
    Список (подпись, Query) без повторов; первая — основная."""
    first, middle = person.first_name, person.middle_name
    raw = [(person.last_name, first, middle)]
    if person.maiden_name:
        raw.append((person.maiden_name, first, middle))
    if person.orig_last_name or person.orig_first_name:
        raw.append((person.orig_last_name or person.last_name, person.orig_first_name or first,
                    person.orig_middle_name or middle))
        if person.orig_maiden_name:
            raw.append((person.orig_maiden_name, person.orig_first_name or first, person.orig_middle_name or middle))
    for line in person.other_names_list:
        words = line.split()
        if len(words) == 1:
            raw.append((words[0], first, middle))
        elif len(words) == 2:
            raw.append((words[0], words[1], ""))
        else:
            raw.append((words[0], words[1], " ".join(words[2:])))
    years = _years(person)
    out, seen = [], set()
    for last, f, m in raw:
        if not (last or f):
            continue
        q = Query(last.strip(), f.strip(), m.strip(), *years)
        sig = (q.last.lower(), q.first.lower(), q.middle.lower())
        if sig in seen:
            continue
        seen.add(sig)
        out.append(q)
    return out


def _years(person):
    b = dates.safe_parse(person.birth_date)
    if not b:
        return (None, None, None)
    if b.qualifier == "range":
        return (None, b.year, b.year_to)
    if b.qualifier in ("about", "before", "after"):
        return (None, b.year - (5 if b.qualifier == "before" else 2), b.year + (5 if b.qualifier == "after" else 2))
    return (b.year, b.year - 1, b.year + 1)


def relevant_groups(person):
    """Какие группы источников раскрыть сразу — по годам жизни и событиям; остальные свёрнуты."""
    b, d = dates.safe_parse(person.birth_date), dates.safe_parse(person.death_date)
    kinds = {e.kind for e in person.events.all()}
    out = {"gen", "web"}
    if not b:
        return out | {"ww2", "repr", "camps"}
    born = b.year
    died = d.year if d else None
    if 1870 <= born <= 1931 or (died and 1941 <= died <= 1946) or kinds & {"military", "award"}:
        out |= {"ww2", "camps"}
    if 1850 <= born <= 1902:
        out.add("ww1")
    if born <= 1940 or "repression" in kinds:
        out.add("repr")
    if died:
        out.add("graves")
    return out


def search_links(person):
    """Группы со ссылками для карточки человека."""
    variants = name_variants(person)
    if not variants:
        return []
    main = variants[0]
    open_groups = relevant_groups(person)
    groups = []
    for code, title in GROUPS:
        items = []
        for a in _LIST:
            if a.group != code:
                continue
            if a.build:
                links = [{"label": _label(v, main, len(variants)), "url": a.build(v)} for v in variants]
                items.append({"archive": a, "links": links})
            else:
                text = {"fio": main.fio, "fi": main.fi, "last": main.last}[a.hint]
                if main.year and a.hint == "fio":
                    text += f", {main.year}"
                rest = [{"fio": v.fio, "fi": v.fi, "last": v.last}[a.hint] for v in variants[1:]]
                items.append({"archive": a, "links": [], "type_in": list(dict.fromkeys([text, *rest]))})
        groups.append({"code": code, "title": title, "items": items, "open": code in open_groups})
    groups.sort(key=lambda g: not g["open"])
    return groups


def _label(v, main, n):
    if v is main:
        return main.last or main.fio if n > 1 else "Искать"
    if (v.first, v.middle) == (main.first, main.middle):
        return v.last
    return v.fio

"""Название кровного родства двух людей по-русски.

Ищем ближайших общих предков. Пусть a — сколько поколений от A до общего предка, b — от B.
По паре (a, b) и полу B получаем, кем B приходится A: (0, 2) — внук, (2, 1) — дядя, (2, 2) — двоюродный брат,
(3, 1) — двоюродный дедушка (брат деда), (1, 3) — внучатый племянник и т. д.

Модуль не знает о базе: на входе словарь {id: (father_id, mother_id, gender)}.
"""
from collections import deque

# основа прилагательного степени: 2 — двоюродный, 3 — троюродный…
DEGREE = {2: "двоюродн", 3: "троюродн", 4: "четвероюродн", 5: "пятиюродн", 6: "шестиюродн",
          7: "семиюродн", 8: "восьмиюродн", 9: "девятиюродн", 10: "десятиюродн"}


def _adj(stem, g, hard=False):
    """Окончание прилагательного: двоюродн → двоюродный / двоюродная; родн (hard) → родной / родная."""
    return stem + ("ая" if g == "F" else "ой" if hard else "ый")


def _degree(n, g):
    return _adj(DEGREE.get(n, f"{n}-юродн"), g)


def _pick(g, m, f):
    """Слово по полу; пол неизвестен — оба варианта."""
    if g == "M":
        return m
    if g == "F":
        return f
    return m if m == f else f"{m} или {f}"


def _phrase(g, m_parts, f_parts):
    """Фраза из частей: пустые части пропускаются."""
    m = " ".join(p for p in m_parts if p)
    f = " ".join(p for p in f_parts if p)
    return _pick(g, m, f)


def term(a, b, g, half=""):
    """Кем приходится B человеку A. a, b — поколения до общего предка, g — пол B (M/F/U).
    half — для братьев и сестёр: "full" (оба родителя общие), "father", "mother" (общий только один), "".
    Возвращает (название, [другие названия того же родства])."""
    pra = lambda k: "пра" * k  # noqa: E731
    if a == 0 and b == 0:
        return "тот же человек", []
    if a == 0:                                        # B — потомок A
        if b == 1:
            return _pick(g, "сын", "дочь"), []
        return _pick(g, pra(b - 2) + "внук", pra(b - 2) + "внучка"), []
    if b == 0:                                        # B — предок A
        if a == 1:
            return _pick(g, "отец", "мать"), []
        return _pick(g, pra(a - 2) + "дедушка", pra(a - 2) + "бабушка"), []
    if a == b:
        if a == 1:
            q = {"full": ("родн", True), "father": ("единокровн", False), "mother": ("единоутробн", False)}.get(half)
            if not q:
                return _pick(g, "брат", "сестра"), []
            return _phrase(g, [_adj(q[0], "M", q[1]), "брат"], [_adj(q[0], "F", q[1]), "сестра"]), []
        return _phrase(g, [_degree(a, "M"), "брат"], [_degree(a, "F"), "сестра"]), []
    if a > b:                                         # B — из старшего поколения
        gap, n = a - b, b
        if gap == 1:                                  # брат / двоюродный брат родителя
            pre = (_degree(n, "M"), _degree(n, "F")) if n > 1 else ("", "")
            return _phrase(g, [pre[0], "дядя"], [pre[1], "тётя"]), []
        # брат деда — двоюродный дедушка, двоюродный брат деда — троюродный
        return _phrase(g, [_degree(n + 1, "M"), pra(gap - 2) + "дедушка"],
                       [_degree(n + 1, "F"), pra(gap - 2) + "бабушка"]), []
    gap, n = b - a, a                                 # B — из младшего поколения
    if gap == 1:                                      # ребёнок брата / двоюродного брата
        pre = (_degree(n, "M"), _degree(n, "F")) if n > 1 else ("", "")
        return _phrase(g, [pre[0], "племянник"], [pre[1], "племянница"]), []
    grand = _phrase(g, [_degree(n + 1, "M"), pra(gap - 2) + "внук"], [_degree(n + 1, "F"), pra(gap - 2) + "внучка"])
    if n == 1:                                        # внук брата: внучатый племянник, он же двоюродный внук
        return _phrase(g, [pra(gap - 2) + "внучатый", "племянник"], [pra(gap - 2) + "внучатая", "племянница"]), [grand]
    return grand, []


def _up(people, start):
    """Все предки start (и он сам) с числом поколений и тем, через кого к ним пришли (для цепочки)."""
    depth, via = {start: 0}, {start: None}
    queue = deque([start])
    while queue:
        x = queue.popleft()
        for parent in people.get(x, (None, None, "U"))[:2]:
            if parent and parent in people and parent not in depth:
                depth[parent] = depth[x] + 1
                via[parent] = x
                queue.append(parent)
    return depth, via


def _chain(via, top):
    """Цепочка от человека вверх до предка top: [человек, …, top]."""
    out = [top]
    while via[out[-1]] is not None:
        out.append(via[out[-1]])
    return out[::-1]


def relations(people, a_id, b_id):
    """Все линии кровного родства A и B, ближайшая первой. Каждая — словарь:
    a, b — поколения до общего предка; ancestors — общие предки (супружеская пара — оба);
    path — цепочка людей от A через общего предка к B; term / aliases — кем B приходится A;
    back / back_aliases — кем A приходится B."""
    if a_id not in people or b_id not in people:
        return []
    da, va = _up(people, a_id)
    db, vb = _up(people, b_id)
    common = set(da) & set(db)
    if not common:
        return []
    # ближайшие: общие предки, которые не являются предками другого общего предка
    above = set()
    for c in common:
        above |= set(_up(people, c)[0]) - {c}
    lowest = sorted(common - above, key=lambda c: (da[c] + db[c], da[c], c))
    # отец и мать на одной линии (те же дети на обеих ветвях) — одна линия родства
    lines = {}
    for c in lowest:
        lines.setdefault((da[c], db[c], va[c], vb[c]), []).append(c)
    out = []
    for (a, b, _, _), ancestors in lines.items():
        half = ""
        if a == b == 1:
            half = _half(people, a_id, b_id, ancestors)
        g_a, g_b = people[a_id][2], people[b_id][2]
        top = ancestors[0]
        name, aliases = term(a, b, g_b, half)
        back, back_aliases = term(b, a, g_a, half)
        out.append({"a": a, "b": b, "ancestors": ancestors, "half": half,
                    "path": _chain(va, top) + _chain(vb, top)[::-1][1:],
                    "term": name, "aliases": aliases, "back": back, "back_aliases": back_aliases})
    out.sort(key=lambda r: (r["a"] + r["b"], abs(r["a"] - r["b"])))
    return out


def _half(people, a_id, b_id, ancestors):
    """Родные, единокровные или единоутробные. Если второй родитель у кого-то не указан — неизвестно."""
    fa, ma, _ = people[a_id]
    fb, mb, _ = people[b_id]
    if fa and fa == fb and ma and ma == mb:
        return "full"
    if len(ancestors) == 1:
        if fa and fa == fb and ma and mb and ma != mb:
            return "father"
        if ma and ma == mb and fa and fb and fa != fb:
            return "mother"
    return ""


def family_graph(family):
    """Словарь для relations() по семье — один запрос."""
    return {pk: (f, m, g) for pk, f, m, g in family.people.values_list("pk", "father_id", "mother_id", "gender")}


def step_label(people, prev, cur):
    """Кем cur приходится prev в цепочке: отец/мать (вверх), сын/дочь (вниз) или муж/жена."""
    g = people[cur][2]
    if cur in people[prev][:2]:
        return _pick(g, "отец", "мать")
    if prev in people[cur][:2]:
        return _pick(g, "сын", "дочь")
    return _spouse(g)


# ---------------------------------------------------------------- свойство: родство через браки

# родительный падеж существительных из названий родства
NOUN_GEN = {
    "сын": "сына", "дочь": "дочери", "внук": "внука", "внучка": "внучки", "отец": "отца", "мать": "матери",
    "дедушка": "дедушки", "бабушка": "бабушки", "брат": "брата", "сестра": "сестры", "дядя": "дяди",
    "тётя": "тёти", "племянник": "племянника", "племянница": "племянницы", "муж": "мужа", "жена": "жены",
    "супруг(а)": "супруга(и)", "тесть": "тестя", "тёща": "тёщи", "свёкор": "свёкра", "свекровь": "свекрови",
    "шурин": "шурина", "свояченица": "свояченицы", "деверь": "деверя", "золовка": "золовки",
    "пасынок": "пасынка", "падчерица": "падчерицы", "невестка": "невестки", "зять": "зятя",
    "мачеха": "мачехи", "отчим": "отчима", "сват": "свата", "сватья": "сватьи", "свояк": "свояка",
}


ADJ_GEN = {"бывший": "бывшего", "бывшая": "бывшей", "бывший(ая)": "бывшего(ей)"}


def genitive(phrase):
    """«двоюродный брат» → «двоюродного брата», «прабабушка» → «прабабушки». Только для наших названий."""
    out = []
    for w in phrase.split():
        if w in ADJ_GEN:
            w = ADJ_GEN[w]
        elif w.endswith(("ый", "ой")):
            w = w[:-2] + "ого"
        elif w.endswith("ая"):
            w = w[:-2] + "ой"
        else:
            core = w
            while core.startswith("пра") and core not in NOUN_GEN:
                core = core[3:]
            if core in NOUN_GEN:
                w = w[:len(w) - len(core)] + NOUN_GEN[core]
        out.append(w)
    return " ".join(out)


def _spouse(g):
    return {"M": "муж", "F": "жена"}.get(g, "супруг(а)")


class Name:
    """Название родства в именительном и родительном падеже (для составных: «брат жены»)."""

    def __init__(self, nom, gen=None, aliases=()):
        self.nom, self.gen, self.aliases = nom, gen or genitive(nom), list(aliases)

    def __repr__(self):
        return f"Name({self.nom!r})"


def blood_map(people, pid):
    """Все кровные родственники pid: {x: (a, b)} — поколений от pid и от x до ближайшего общего предка."""
    up, _ = _up(people, pid)
    children = {}
    for x, (f, m, _) in people.items():
        for par in (f, m):
            if par:
                children.setdefault(par, []).append(x)
    out = {}
    for anc, a in sorted(up.items(), key=lambda kv: kv[1]):
        depth, queue = {anc: 0}, deque([anc])
        while queue:
            x = queue.popleft()
            if x not in out or a + depth[x] < sum(out[x]):
                out[x] = (a, depth[x])
            for c in children.get(x, ()):
                if c not in depth:
                    depth[c] = depth[x] + 1
                    queue.append(c)
    return out


def _blood_name(ab, g):
    name, aliases = term(ab[0], ab[1], g)
    return Name(name, aliases=aliases)


def _ex(g):
    return {"M": "бывший", "F": "бывшая"}.get(g, "бывший(ая)")


def _spouse_word(g, ex=False):
    """«жена», «бывший муж»."""
    return (_ex(g) + " " if ex else "") + _spouse(g)


def _spouse_relative(ab, g_spouse, g, ex=False):
    """Кровный родственник супруга: ab — (поколения супруга, поколения родственника), g — пол родственника.
    ex — брак расторгнут: «бывший тесть», «сын бывшей жены»."""
    if g_spouse == "F":
        special = {(1, 0): ("тесть", "тёща"), (1, 1): ("шурин", "свояченица")}.get(ab)
    elif g_spouse == "M":
        special = {(1, 0): ("свёкор", "свекровь"), (1, 1): ("деверь", "золовка")}.get(ab)
    else:
        special = None
    if ab == (0, 1):
        special = None if ex else ("пасынок", "падчерица")
    if special:
        nom = _pick(g, *special)
        return Name(f"{_ex(g)} {nom}" if ex and g in "MF" else nom)
    base, tail = _blood_name(ab, g), genitive(_spouse_word(g_spouse, ex))
    return Name(f"{base.nom} {tail}", f"{base.gen} {tail}")


def _relative_spouse(ab, g_rel, g, ex=False):
    """Супруг(а) кровного родственника: ab — (поколения от меня, поколения родственника), g — пол супруга.
    ex — брак расторгнут: «бывший зять», «бывшая жена отца» (не «мачеха»)."""
    special = {(0, 1): ("зять", "невестка"), (1, 1): ("зять", "невестка"),
               (1, 0): ("отчим", "мачеха"), (2, 1): ("дядя", "тётя")}.get(ab)
    if ex and ab in ((1, 0), (2, 1)):
        special = None
    rel = _blood_name(ab, g_rel)
    if special:
        nom = _pick(g, *special)
        if ex and g in "MF":
            return Name(f"{_ex(g)} {nom}")
        aliases = ["сноха"] if ab == (0, 1) and g == "F" else []
        if ab == (2, 1):
            aliases = [f"{_spouse(g)} {rel.gen}"]
        return Name(nom, aliases=aliases)
    word = _spouse_word(g, ex)
    return Name(f"{word} {rel.gen}", f"{genitive(word)} {rel.gen}")


def _name_one(people, ba, bb, a, b, x, y, ex=False):
    """Кем b приходится a, если a ~ x (кровь) = y (брак, ex — расторгнут) ~ b (кровь)."""
    g = lambda pid: people[pid][2]  # noqa: E731
    ax = ba[x]                       # (от a, от x)
    yb = bb[y][::-1]                 # (от y, от b)
    if x == a:
        return _spouse_relative(yb, g(y), g(b), ex)
    if y == b:
        return _relative_spouse(ax, g(x), g(b), ex)
    if ax == (0, 1) and yb == (1, 0):
        nom = _pick(g(b), "сват", "сватья")
        return Name(f"{_ex(g(b))} {nom}" if ex and g(b) in "MF" else nom)
    via = _relative_spouse(ax, g(x), g(y), ex)  # кем y приходится a: невестка, жена внука…
    base = _blood_name(yb, g(b))
    return Name(f"{base.nom} {via.gen}", f"{base.gen} {via.gen}")


def _name_two(people, bs, a, s, r, b, ex_as=False, ex_rb=False):
    """Кем b приходится a, если a = s (брак) ~ r (кровь) = b (брак): свояк, жена деверя, муж золовки…"""
    g = lambda pid: people[pid][2]  # noqa: E731
    if s == r:                                  # другая жена того же мужа
        other = _ex(g(b)) + " " if ex_rb else "" if ex_as else {"M": "другой ", "F": "другая "}.get(g(b), "другой(ая) ")
        return Name(f"{other}{_spouse(g(b))} {genitive(_spouse_word(g(s), ex_as))}")
    sr = bs[r]
    if sr == (1, 1) and g(s) == g(r) == "F" and g(a) == g(b) == "M":
        return Name("бывший свояк" if ex_as or ex_rb else "свояк")
    rname = _spouse_relative(sr, g(s), g(r), ex_as)
    word = _spouse_word(g(b), ex_rb)
    return Name(f"{word} {rname.gen}", f"{genitive(word)} {rname.gen}")


def in_law(people, unions, a_id, b_id, limit=3):
    """Родство через браки (если кровного нет). unions — [(p, q, развод)], пары супругов.
    Возвращает линии как relations(): term, aliases, back, back_aliases, path (цепочка с супругами)."""
    if a_id not in people or b_id not in people:
        return []
    unions = [(u[0], u[1], bool(u[2]) if len(u) > 2 else False) for u in unions]
    spouses, divorced = {}, set()
    for p, q, div in unions:
        spouses.setdefault(p, set()).add(q)
        spouses.setdefault(q, set()).add(p)
        if div:
            divorced.add(frozenset((p, q)))
    ex = lambda p, q: frozenset((p, q)) in divorced  # noqa: E731
    ba, bb = blood_map(people, a_id), blood_map(people, b_id)

    def path(x, y):
        return relations(people, x, y)[0]["path"]

    found = []          # (цена, название, обратное, цепочка)
    for p, q, _ in unions:
        for x, y in ((p, q), (q, p)):
            if x in ba and y in bb and (x, y) != (a_id, b_id):
                cost = sum(ba[x]) + sum(bb[y]) + 1
                found.append((cost, lambda x=x, y=y: (_name_one(people, ba, bb, a_id, b_id, x, y, ex(x, y)),
                                                      _name_one(people, bb, ba, b_id, a_id, y, x, ex(x, y)),
                                                      path(a_id, x) + path(y, b_id))))
    if not found:
        for s in spouses.get(a_id, ()):
            bs = blood_map(people, s)
            for r in spouses.get(b_id, ()):
                if r in bs and r != a_id and s != b_id:
                    br = blood_map(people, r)
                    found.append((sum(bs[r]) + 2, lambda s=s, r=r, bs=bs, br=br: (
                        _name_two(people, bs, a_id, s, r, b_id, ex(a_id, s), ex(r, b_id)),
                        _name_two(people, br, b_id, r, s, a_id, ex(r, b_id), ex(a_id, s)),
                        [a_id] + path(s, r) + [b_id])))
    if not found:
        return []
    best = min(c for c, _ in found)
    out, seen = [], set()
    for cost, make in sorted(found, key=lambda t: t[0]):
        if cost > best + 1 or len(out) >= limit:
            break
        name, back, chain = make()
        if name.nom in seen:
            continue
        seen.add(name.nom)
        out.append({"kind": "inlaw", "term": name.nom, "aliases": name.aliases,
                    "back": back.nom, "back_aliases": back.aliases, "path": chain, "ancestors": [], "a": 0, "b": 0})
    return out

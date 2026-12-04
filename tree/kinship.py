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
    """Кем cur приходится prev в цепочке: отец/мать (вверх) или сын/дочь (вниз)."""
    g = people[cur][2]
    if cur in people[prev][:2]:
        return _pick(g, "отец", "мать")
    return _pick(g, "сын", "дочь")

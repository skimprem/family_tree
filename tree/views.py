from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, F, Q
from django.db.models.functions import Lower
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import archives, dates, kinship
from .access import get_family
from .forms import CommentForm, FamilyForm, LifeEventForm, PartnershipForm, PersonForm, PlaceForm, SourceForm
from .models import (Activity, Comment, Family, LifeEvent, Membership, Partnership, Person, Place, Source, log,
                     normalize)


def home(request):
    user = request.user
    families = Family.objects.all() if user.is_superuser else user.families.all()
    families = families.annotate(n_people=Count("people", distinct=True), n_photos=Count("photos", distinct=True))
    if families.count() == 1 and not request.GET.get("all") and not user.can_create_families:
        return redirect(families.first())
    return render(request, "tree/home.html", {"families_list": families})


def family_create(request):
    if not (request.user.can_create_families or request.user.is_superuser):
        messages.error(request, "Создавать семьи вам пока не разрешено — обратитесь к администратору")
        return redirect("tree:home")
    form = FamilyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            family = form.save(commit=False)
            family.created_by = request.user
            family.save()
            Membership.objects.create(family=family, user=request.user, role="owner")
            log(family, request.user, "создал(а) семью", family)
        messages.success(request, "Семья создана. Добавьте первого человека — например, себя.")
        return redirect("tree:person_new", family.slug)
    return render(request, "tree/family_form.html", {"form": form})


def family_detail(request, slug):
    family = get_family(request, slug)
    stats = family.people.aggregate(
        total=Count("id"), living=Count("id", filter=Q(is_living=True)),
        men=Count("id", filter=Q(gender="M")), women=Count("id", filter=Q(gender="F")))
    years = family.people.exclude(birth_sort=None).order_by("birth_sort").values_list("birth_sort", flat=True)
    oldest = years.first()
    generations = _generations(family)
    my = Membership.objects.filter(family=family, user=request.user).select_related("person").first()
    return render(request, "tree/family.html", {
        "stats": stats, "oldest_year": oldest // 10000 if oldest else None, "generations": generations,
        "recent_photos": family.photos.order_by("-uploaded_at")[:8],
        "activity": family.activity.select_related("user")[:10],
        "recent_comments": [c for c in family.comments.filter(is_note=False).select_related(
            "author", "person", "photo").order_by("-created_at")[:5]],
        "me": my.person if my else None,
    })


def _generations(family):
    parents = {pk: (f, m) for pk, f, m in family.people.values_list("pk", "father_id", "mother_id")}
    depth = {}

    def d(pk, guard=0):
        if pk in depth:
            return depth[pk]
        f, m = parents.get(pk, (None, None))
        val = 1 + max([d(x, guard + 1) for x in (f, m) if x and x in parents and guard < 200] or [0])
        depth[pk] = val
        return val

    return max((d(pk) for pk in parents), default=0)


def tree_view(request, slug):
    family = get_family(request, slug)
    focus = request.GET.get("focus")
    person = family.people.filter(key=focus).first() if focus else None
    if person is None:
        me = Membership.objects.filter(family=family, user=request.user).values_list("person__key", flat=True).first()
        person = (family.root_person or family.people.filter(key=me).first() or
                  family.people.order_by(F("birth_sort").desc(nulls_last=True)).first())
    return render(request, "tree/tree.html", {
        "focus": person, "view": request.GET.get("view", "hourglass"),
    })


def tree_json(request, slug):
    """Всё древо одним запросом: раскладку считает браузер, сервер только отдаёт данные."""
    family = get_family(request, slug)
    people = []
    for p in family.people.all().order_by(F("birth_sort").asc(nulls_last=True), "child_order", "pk"):
        people.append({
            "id": p.pk, "key": p.key, "name": p.short_name,
            # без имени фамилия уже в name (short_name = full_name) — не повторяем её второй строкой
            "surname": (p.last_name or p.maiden_name) if (p.first_name or p.middle_name) else "",
            "full": p.full_name, "g": p.gender, "years": p.lifespan, "living": p.is_living,
            # написание в оригинале — для переключателя на древе
            "oname": p.orig_short_name or None, "osurname": (p.orig_last_name or p.orig_maiden_name) or None,
            "ofull": p.orig_full_name or None,
            "f": p.father_id, "m": p.mother_id,
            "img": reverse("tree:avatar", args=[p.pk, p.avatar_id]) if p.avatar_id else None,
            "url": p.get_absolute_url(),
        })
    unions = [[u.person1_id, u.person2_id, u.divorced] for u in family.partnerships.all()]
    return JsonResponse({"people": people, "unions": unions,
                         "root": family.root_person_id, "can_edit": family.can_edit(request.user)})


def family_map(request, slug):
    """Карта семьи: места с координатами и события в них. Данные — в странице, рисует браузер."""
    family = get_family(request, slug)
    places = {}
    for pl in family.places.filter(lat__isnull=False, lon__isnull=False):
        places[pl.pk] = {"id": pl.pk, "key": pl.key, "name": pl.display, "region": pl.region,
                         "lat": pl.lat, "lon": pl.lon, "prec": pl.geo_precision, "url": pl.get_absolute_url()}

    def year(text):
        d = dates.safe_parse(text)
        return d.year if d else None

    def display(text):
        d = dates.safe_parse(text)
        return d.display() if d else (text or "")

    people, events = [], []
    for p in family.people.order_by(Lower("last_name"), Lower("first_name"), "pk"):
        people.append({"id": p.pk, "key": p.key, "name": p.full_name, "g": p.gender, "years": p.lifespan,
                       "url": p.get_absolute_url(), "f": p.father_id, "m": p.mother_id})
        death_y = year(p.death_date)
        for kind, place_id, date_text, y in (
                ("birth", p.birth_place_id, p.birth_date, year(p.birth_date)),
                ("death", p.death_place_id, p.death_date, death_y),
                ("burial", p.burial_place_id, p.death_date if p.burial_place_id != p.death_place_id else "", death_y)):
            if place_id in places:
                events.append({"t": kind, "pl": place_id, "who": [p.pk], "y": y, "d": display(date_text)})
    for ev in family.life_events.filter(place__isnull=False):
        if ev.place_id in places:
            d = dates.safe_parse(ev.date) or dates.safe_parse(ev.end_date)
            events.append({"t": "life", "pl": ev.place_id, "who": [ev.person_id], "y": d.year if d else None,
                           "d": ev.when, "label": ev.label, "icon": ev.icon})
    for u in family.partnerships.filter(start_place__isnull=False):
        if u.start_place_id in places:
            events.append({"t": "union", "pl": u.start_place_id, "who": [u.person1_id, u.person2_id],
                           "y": year(u.start_date), "d": display(u.start_date)})
    for ph in family.photos.filter(place__isnull=False).prefetch_related("tags"):
        if ph.place_id in places:
            events.append({"t": "photo", "pl": ph.place_id, "who": [t.person_id for t in ph.tags.all()],
                           "y": year(ph.date), "d": display(ph.date), "title": str(ph),
                           "url": ph.get_absolute_url(), "thumb": ph.url()})

    focus = family.people.filter(key=request.GET.get("person")).first() if request.GET.get("person") else None
    if focus is None:
        me = Membership.objects.filter(family=family, user=request.user).values_list("person_id", flat=True).first()
        focus_id = me or family.root_person_id
    else:
        focus_id = focus.pk
    total_places = family.places.count()
    return render(request, "tree/map.html", {
        "map_data": {"places": list(places.values()), "people": people, "events": events, "focus": focus_id,
                     "line": request.GET.get("line", "all"), "place": request.GET.get("place", "")},
        "unmapped": total_places - len(places), "mapped": len(places),
    })


def people_list(request, slug):
    family = get_family(request, slug)
    qs = family.people.select_related("father", "mother", "birth_place")
    q = request.GET.get("q", "").strip()
    if q:
        for word in normalize(q).split():
            qs = qs.filter(search_text__contains=word)
    sort = request.GET.get("sort", "name")
    qs = {"birth": qs.order_by(F("birth_sort").asc(nulls_last=True)),
          "-birth": qs.order_by(F("birth_sort").desc(nulls_last=True)),
          "updated": qs.order_by("-updated_at")}.get(sort, qs)
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"results": [{"id": p.pk, "key": p.key, "name": p.full_name, "years": p.lifespan,
                                          "url": p.get_absolute_url()} for p in qs[:20]]})
    page = Paginator(qs, 60).get_page(request.GET.get("page"))
    return render(request, "tree/people.html", {"page": page, "q": q, "sort": sort})


def person_detail(request, slug, key):
    family = get_family(request, slug)
    person = get_object_or_404(
        Person.objects.select_related("father", "mother", "avatar", "linked_person__family", "birth_place",
                                      "death_place", "burial_place"), family=family, key=key)
    partnerships = []
    children = list(person.children().select_related("father", "mother"))
    used = set()
    for u in person.partnerships():
        other = u.other(person)
        kids = [c for c in children if other.pk in (c.father_id, c.mother_id)]
        used |= {c.pk for c in kids}
        partnerships.append({"union": u, "partner": other, "children": kids})
    other_children = [c for c in children if c.pk not in used]
    linked = person.linked_person if person.linked_person and person.linked_person.family.can_view(
        request.user) else None
    backlinks = [p for p in Person.objects.filter(linked_person=person).select_related("family")
                 if p.family.can_view(request.user)]
    comments = [c for c in person.comments.select_related("author") if c.visible_to(request.user, family)]
    claimed_by = Membership.objects.filter(family=family, person=person).select_related("user").first()
    timeline = life_timeline(person, partnerships)
    me = Membership.objects.filter(family=family, user=request.user).select_related("person").first()
    kin_to_me = None
    if me and me.person and me.person.pk != person.pk:
        kin = kinship_between(family, me.person, person)
        kin_to_me = kin["spouse"] or (kin["lines"][0]["term"] if kin["lines"] else "")
    route = [{"lat": t["place"].lat, "lon": t["place"].lon, "name": t["place"].display, "label": t["label"],
              "when": t["when"], "url": t["place"].get_absolute_url()}
             for t in timeline if t["place"] and t["place"].has_coords]
    return render(request, "tree/person.html", {
        "timeline": timeline, "route": route, "claimed_by": claimed_by, "kin_to_me": kin_to_me, "event_kinds": LifeEvent.KINDS[:7],
        "person": person, "partnerships": partnerships, "other_children": other_children,
        "siblings": person.siblings(), "photos": person.photos.all()[:24],
        "linked": linked, "backlinks": backlinks, "comments": comments, "comment_form": CommentForm(),
        "sources": person.sources.all(),
        # данные живых на чужие сайты не отправляем — поиск по архивам только для умерших
        "archive_groups": [] if person.is_living else archives.search_links(person),
    })


def kinship_between(family, a, b, graph=None):
    """Кем b приходится a: супруг(а) и линии кровного родства (с людьми цепочки и общими предками)."""
    spouse = ""
    for u in a.partnerships():
        if u.other(a).pk == b.pk:
            word = {"M": "муж", "F": "жена"}.get(b.gender, "супруг(а)")
            back = {"M": "муж", "F": "жена"}.get(a.gender, "супруг(а)")
            pre = ({"M": "бывший ", "F": "бывшая "}, "бывший(ая) ") if u.divorced else ({}, "")
            spouse = (pre[0].get(b.gender, pre[1]) if u.divorced else "") + word
            spouse_back = (pre[0].get(a.gender, pre[1]) if u.divorced else "") + back
            break
    graph = graph or kinship.family_graph(family)
    lines = kinship.relations(graph, a.pk, b.pk)
    if not lines and not spouse:
        unions = family.partnerships.values_list("person1_id", "person2_id", "divorced")
        lines = kinship.in_law(graph, list(unions), a.pk, b.pk)
    if lines:
        ids = {i for r in lines for i in r["path"] + r["ancestors"]}
        people = family.people.select_related("avatar").in_bulk(ids)
        for r in lines:
            r["steps"] = [{"person": people[pid], "label": kinship.step_label(graph, prev, pid) if prev else ""}
                          for prev, pid in zip([None] + r["path"][:-1], r["path"])]
            r["common"] = [people[pid] for pid in r["ancestors"]]
            # по родству старше, а по годам моложе (или наоборот) — тут чаще всего и путаются
            ya, yb = (a.birth.year if a.birth else None), (b.birth.year if b.birth else None)
            r["age_note"] = ""
            if ya and yb and r["a"] != r["b"] and r.get("kind") != "inlaw":
                diff = yb - ya   # > 0 — b моложе
                if r["a"] > r["b"] and diff > 0:
                    r["age_note"] = f"По годам моложе на {diff} {_years(diff)}, но по родству — из старшего поколения."
                elif r["a"] < r["b"] and diff < 0:
                    r["age_note"] = f"По годам старше на {-diff} {_years(-diff)}, но по родству — из младшего поколения."
    return {"spouse": spouse, "spouse_back": spouse_back if spouse else "", "lines": lines}


def _years(n):
    if n % 10 == 1 and n % 100 != 11:
        return "год"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "года"
    return "лет"


def kinship_view(request, slug):
    """Кем приходятся друг другу два человека: ?a=key&b=key (по умолчанию a — «Это я»)."""
    family = get_family(request, slug)
    me = Membership.objects.filter(family=family, user=request.user).select_related("person").first()
    a_key = request.GET.get("a") or (me.person.key if me and me.person else "")
    b_key = request.GET.get("b", "")
    found = {p.key: p for p in family.people.select_related("avatar").filter(key__in=[a_key, b_key])}
    a, b = found.get(a_key), found.get(b_key)
    kin = kinship_between(family, a, b) if a and b and a.pk != b.pk else None
    if request.headers.get("Accept") == "application/json":
        # для режима «Родство» на древе: названия и цепочка людей (id), ближайшая линия первой
        lines = []
        if kin and kin["spouse"]:
            lines.append({"term": kin["spouse"], "back": kin["spouse_back"], "aliases": [], "back_aliases": [],
                          "path": [a.pk, b.pk], "kind": "spouse"})
        for r in (kin or {}).get("lines", []):
            lines.append({"term": r["term"], "back": r["back"], "aliases": r["aliases"],
                          "back_aliases": r["back_aliases"], "path": r["path"], "kind": r.get("kind", "blood"),
                          "age_note": r.get("age_note", "")})
        return JsonResponse({"a": a and a.pk, "b": b and b.pk, "lines": lines,
                             "url": request.path + f"?a={a.key if a else ''}&b={b.key if b else ''}"})
    return render(request, "tree/kinship.html", {"a": a, "b": b, "kin": kin, "same": a and b and a.pk == b.pk})


def life_timeline(person, partnerships):
    """Жизненный путь по порядку: рождение, события, браки, смерть, захоронение."""
    female = person.gender == "F"
    items = []

    def add(kind, icon, label, date_text, place, sort_default, event=None, description="", end_text=""):
        if not (date_text or place or end_text or event):
            return
        d = dates.safe_parse(date_text) or dates.safe_parse(end_text)
        when = event.when if event else (d.display() if d else date_text)
        items.append({"kind": kind, "icon": icon, "label": label, "when": when, "place": place,
                      "event": event, "description": description,
                      "sort": d.sort_key if d else sort_default})

    add("birth", "✦", "Родилась" if female else "Родился", person.birth_date, person.birth_place, -1)
    for e in person.events.select_related("place"):
        add("event", e.icon, e.label, e.date, e.place, 10 ** 9 - 1, event=e, description=e.description,
            end_text=e.end_date)
    for item in partnerships:
        u = item["union"]
        add("union", "⚭", f"{u.get_kind_display()}: {item['partner'].full_name}", u.start_date, u.start_place,
            10 ** 9 - 1)
    if not person.is_living:
        add("death", "✝", "Умерла" if female else "Умер", person.death_date, person.death_place, 10 ** 9)
        if person.burial_place_id and person.burial_place_id != person.death_place_id:
            add("burial", "⚘", "Похоронена" if female else "Похоронен", "", person.burial_place,
                (items[-1]["sort"] + 1) if items and items[-1]["kind"] == "death" else 10 ** 9 + 1)
    items.sort(key=lambda t: t["sort"])
    return items


def event_edit(request, slug, key, pk=None):
    family = get_family(request, slug, "edit")
    person = get_object_or_404(Person, family=family, key=key)
    event = get_object_or_404(LifeEvent, person=person, pk=pk) if pk else None
    initial = {"kind": request.GET.get("kind", "other")}
    source = person.sources.filter(pk=request.GET.get("source") or 0).first() if not event else None
    if source:  # событие по находке в архиве: тип по разделу архива, ссылка на источник в подробностях
        initial = {"kind": SOURCE_EVENT_KIND.get(source.archive, "other"), "title": source.title,
                   "description": source_text(source)}
    form = LifeEventForm(request.POST or None, instance=event, person=person, initial=initial)
    if request.method == "POST":
        if "delete" in request.POST and event:
            event.delete()
            log(family, request.user, f"удалил(а) событие «{event.label}» у", person)
            return redirect(person.get_absolute_url() + "#life")
        if form.is_valid():
            obj = form.save()
            log(family, request.user, f"{'изменил(а)' if event else 'добавил(а)'} событие «{obj.label}» у", person)
            return redirect(person.get_absolute_url() + f"#event-{obj.pk}")
    return render(request, "tree/event_form.html", {"form": form, "person": person, "event": event})


SOURCE_EVENT_KIND = {a.key: {"ww2": "military", "ww1": "military", "repr": "repression"}.get(a.group, "other")
                     for a in archives.ARCHIVES.values()}
SOURCE_EVENT_KIND.update(podvig="award")


def source_text(source):
    parts = [f"Источник: [{source.archive_name or source.title}]({source.url})" if source.url
             else f"Источник: {source.archive_name or source.title}"]
    if source.reference:
        parts.append(f"Шифр: {source.reference}")
    return "\n\n".join(parts + ([source.note] if source.note else []))


def source_edit(request, slug, key, pk=None):
    family = get_family(request, slug, "edit")
    person = get_object_or_404(Person, family=family, key=key)
    source = get_object_or_404(Source, person=person, pk=pk) if pk else None
    initial = {k: request.GET[k] for k in ("archive", "url") if request.GET.get(k)} if not source else {}
    form = SourceForm(request.POST or None, instance=source, person=person, initial=initial)
    if request.method == "POST":
        if "delete" in request.POST and source:
            source.delete()
            log(family, request.user, f"удалил(а) источник «{source.title}» у", person)
            return redirect(person.get_absolute_url() + "#sources")
        if form.is_valid():
            obj = form.save(commit=False)
            if not source:
                obj.created_by = request.user
            obj.save()
            log(family, request.user, f"{'изменил(а)' if source else 'добавил(а)'} источник «{obj.title}» у", person)
            return redirect(obj.get_absolute_url())
    return render(request, "tree/source_form.html", {"form": form, "person": person, "source": source})


RELATIONS = {
    "father": "отца", "mother": "мать", "child": "ребёнка", "partner": "супруга(у)", "sibling": "брата или сестру",
}


def person_edit(request, slug, key=None):
    family = get_family(request, slug, "edit")
    person = get_object_or_404(Person, family=family, key=key) if key else None
    rel, of_key = request.GET.get("rel"), request.GET.get("of")
    anchor = family.people.filter(key=of_key).first() if of_key and rel in RELATIONS else None
    initial = {}
    if anchor and not person:
        initial = _initial_for_relation(rel, anchor)
    form = PersonForm(request.POST or None, instance=person, initial=initial, family=family, user=request.user)
    orphan_sibling = bool(anchor and not person and rel == "sibling" and not (anchor.father_id or anchor.mother_id))
    if request.method == "POST" and form.is_valid() and orphan_sibling:
        # выбранные родители станут и родителями anchor — нельзя выбрать его самого или его потомка
        banned = {anchor.pk} | {p.pk for p in anchor.descendants()}
        for field in ("father", "mother"):
            parent = form.cleaned_data.get(field)
            if parent and parent.pk in banned:
                form.add_error(field, f"Станет родителем и для «{anchor.full_name}» — получится цикл")
    if request.method == "POST" and form.is_valid():
        placeholder = None
        with transaction.atomic():
            new = form.save(commit=False)
            if not new.pk:
                new.created_by = request.user
            new.save()
            if orphan_sibling:
                placeholder = _link_siblings(anchor, new, request.user)
            elif anchor and not person:
                _attach_relation(rel, anchor, new)
            log(family, request.user, "изменил(а)" if person else "добавил(а)", new)
            if placeholder:
                log(family, request.user, "добавил(а) неизвестного отца для", anchor)
        if placeholder:
            messages.success(request, f"Сохранено. Чтобы связать братьев и сестёр, добавлен их отец без имени — "
                                      f"его карточку можно дополнить, когда что-то станет известно.")
        else:
            messages.success(request, "Сохранено")
        if "add_another" in request.POST:
            return redirect(reverse("tree:person_new", args=[slug]) + f"?rel=child&of={new.key}")
        return redirect(new)
    return render(request, "tree/person_form.html", {
        "form": form, "person": person, "anchor": anchor, "rel_label": RELATIONS.get(rel), "rel": rel,
        "orphan_sibling": orphan_sibling,
    })


def _initial_for_relation(rel, anchor):
    if rel == "father":
        return {"gender": "M", "last_name": anchor.last_name if anchor.gender == "M" else ""}
    if rel == "mother":
        return {"gender": "F"}
    if rel == "child":
        data = {"father": anchor.pk} if anchor.gender == "M" else ({"mother": anchor.pk} if anchor.gender == "F" else {})
        partners = anchor.partners()
        if len(partners) == 1:
            other = partners[0]
            data.update({"father": other.pk} if other.gender == "M" else (
                {"mother": other.pk} if other.gender == "F" else {}))
        father = anchor if anchor.gender == "M" else next((p for p in partners if p.gender == "M"), None)
        if father and len(partners) <= 1:
            data["last_name"] = father.last_name
        return data
    if rel == "sibling":
        return {"father": anchor.father_id, "mother": anchor.mother_id,
                "last_name": anchor.father.last_name if anchor.father else
                             (_family_surname(anchor) if anchor.gender == "M" else "")}
    if rel == "partner":
        return {"gender": {"M": "F", "F": "M"}.get(anchor.gender, "U")}
    return {}


def _family_surname(person):
    """Фамилия, с которой человек родился: фамилия при рождении, у мужчины — обычная.
    У женщины без «фамилии при рождении» нынешняя фамилия может быть фамилией мужа — не берём."""
    return person.maiden_name or (person.last_name if person.gender != "F" else "")


def _male_surname(name):
    """Мужская форма русской фамилии: Смирнова → Смирнов, Вяземская → Вяземский; прочие — как есть."""
    if name.endswith(("ская", "цкая")):
        return name[:-2] + "ий"
    if name.endswith(("ова", "ева", "ёва", "ина", "ына")):
        return name[:-1]
    return name


def _link_siblings(anchor, new, user):
    """Брат/сестра для человека без родителей: общие родители — выбранные в форме или неизвестный отец."""
    if new.father_id or new.mother_id:
        anchor.father_id, anchor.mother_id = new.father_id, new.mother_id
        anchor.save(update_fields=["father", "mother"])
        return None
    father = Person(family=anchor.family, gender="M", last_name=_male_surname(_family_surname(anchor) or _family_surname(new)),
                    created_by=user,
                    bio=f"Добавлен автоматически, чтобы связать братьев и сестёр: {anchor.full_name} и "
                        f"{new.full_name}. Имя пока неизвестно — заполните, когда станет известно.")
    father.save()
    anchor.father = new.father = father
    anchor.save(update_fields=["father"])
    new.save(update_fields=["father"])
    return father


def _attach_relation(rel, anchor, new):
    if rel == "father" and not anchor.father_id:
        anchor.father = new
        anchor.save(update_fields=["father"])
    elif rel == "mother" and not anchor.mother_id:
        anchor.mother = new
        anchor.save(update_fields=["mother"])
    elif rel == "partner":
        Partnership.objects.get_or_create(family=anchor.family, person1=anchor, person2=new)
    # Родителей у других родителей ребёнка тоже связать браком, если их ещё не связали
    if rel in ("father", "mother"):
        other = anchor.mother if rel == "father" else anchor.father
        if other and not Partnership.objects.filter(
                Q(person1=other, person2=new) | Q(person1=new, person2=other)).exists():
            Partnership.objects.create(family=anchor.family, person1=new if rel == "father" else other,
                                       person2=other if rel == "father" else new)


@require_POST
def person_delete(request, slug, key):
    family = get_family(request, slug, "edit")
    person = get_object_or_404(Person, family=family, key=key)
    name = str(person)
    if family.root_person_id == person.pk:
        family.root_person = None
        family.save(update_fields=["root_person"])
    person.delete()
    log(family, request.user, "удалил(а)", target=name)
    messages.success(request, f"{name} — удалён(а) из древа")
    return redirect("tree:people", slug)


def partnership_edit(request, slug, key, pk=None):
    family = get_family(request, slug, "edit")
    person = get_object_or_404(Person, family=family, key=key)
    union = get_object_or_404(Partnership, family=family, pk=pk) if pk else None
    form = PartnershipForm(request.POST or None, instance=union, person=person,
                           initial={"person2": request.GET.get("with")})
    if request.method == "POST":
        if "delete" in request.POST and union:
            union.delete()
            log(family, request.user, "удалил(а) союз", person)
            return redirect(person)
        if form.is_valid():
            form.save()
            log(family, request.user, "изменил(а) союз" if union else "добавил(а) союз", person)
            return redirect(person)
    return render(request, "tree/partnership_form.html", {"form": form, "person": person, "union": union})


# ---------------------------------------------------------------- комментарии
@require_POST
def comment_add(request, slug):
    family = get_family(request, slug)
    form = CommentForm(request.POST)
    person = family.people.filter(pk=request.POST.get("person")).first()
    photo = family.photos.filter(pk=request.POST.get("photo")).first()
    if not (person or photo):
        raise Http404
    target = person or photo
    if form.is_valid():
        c = form.save(commit=False)
        c.family, c.person, c.photo, c.author = family, person, photo, request.user
        c.save()
        log(family, request.user, "оставил(а) замечание к" if c.is_note else "прокомментировал(а)", target)
        messages.success(request, "Замечание отправлено редакторам" if c.is_note else "Комментарий добавлен")
    return redirect(target.get_absolute_url() + "#comments")


@require_POST
def comment_action(request, slug, pk):
    family = get_family(request, slug)
    c = get_object_or_404(Comment, family=family, pk=pk)
    action = request.POST.get("action")
    if action == "delete" and (c.author_id == request.user.pk or family.can_manage(request.user)):
        c.delete()
    elif action in ("resolve", "reopen") and c.is_note and family.can_edit(request.user):
        c.resolved = action == "resolve"
        c.resolved_by = request.user if c.resolved else None
        c.save(update_fields=["resolved", "resolved_by"])
    else:
        messages.error(request, "Недостаточно прав")
    nxt = request.POST.get("next")
    if nxt and nxt.startswith("/"):
        return redirect(nxt)
    return redirect(c.target.get_absolute_url() + "#comments")


def notes(request, slug):
    family = get_family(request, slug)
    qs = family.comments.filter(is_note=True).select_related("author", "person", "photo", "resolved_by")
    if not family.can_edit(request.user):
        qs = qs.filter(author=request.user)
    show = request.GET.get("show", "open")
    if show == "open":
        qs = qs.filter(resolved=False)
    return render(request, "tree/notes.html", {"notes": qs.order_by("-created_at"), "show": show})


def activity(request, slug):
    family = get_family(request, slug)
    page = Paginator(Activity.objects.filter(family=family).select_related("user"), 50).get_page(
        request.GET.get("page"))
    return render(request, "tree/activity.html", {"page": page})


# ---------------------------------------------------------------- места
def places(request, slug):
    family = get_family(request, slug)
    qs = family.places.annotate(
        n_born=Count("born", distinct=True), n_died=Count("died", distinct=True),
        n_buried=Count("buried", distinct=True), n_photos=Count("photos", distinct=True),
        n_unions=Count("unions", distinct=True)).order_by(Lower("name"), Lower("region"))
    total = family.places.count()
    with_coords = family.places.filter(lat__isnull=False, lon__isnull=False).count()
    nocoords = bool(request.GET.get("nocoords"))
    if nocoords:
        qs = qs.filter(Q(lat__isnull=True) | Q(lon__isnull=True))
    q = request.GET.get("q", "").strip()
    if q:
        for word in normalize(q).split():
            qs = qs.filter(search_text__contains=word)
    return render(request, "tree/places.html", {"places": qs, "q": q, "nocoords": nocoords, "total": total,
                                                "with_coords": with_coords, "without_coords": total - with_coords})


def place_detail(request, slug, key):
    family = get_family(request, slug)
    place = get_object_or_404(Place, family=family, key=key)
    by_year = F("birth_sort").asc(nulls_last=True)
    return render(request, "tree/place.html", {
        "place": place,
        "born": place.born.order_by(by_year), "died": place.died.order_by(by_year),
        "buried": place.buried.order_by(by_year),
        "unions": place.unions.select_related("person1", "person2"),
        "events": place.events.select_related("person"),
        "photos": place.photos.all()[:24],
    })


def place_edit(request, slug, key=None):
    family = get_family(request, slug, "edit")
    place = get_object_or_404(Place, family=family, key=key) if key else None
    form = PlaceForm(request.POST or None, instance=place, family=family)
    if request.method == "POST":
        if "delete" in request.POST and place:
            place.delete()
            log(family, request.user, "удалил(а) место", target=str(place))
            messages.success(request, "Место удалено из справочника; у людей оно стало пустым")
            return redirect("tree:places", slug)
        if form.is_valid():
            target = form.cleaned_data.get("merge_into")
            obj = form.save()
            if target:
                obj.merge_into(target)
                log(family, request.user, f"объединил(а) место «{obj.name}» с", target)
                messages.success(request, f"Объединено с «{target.label}»")
                return redirect(target)
            log(family, request.user, "изменил(а) место" if place else "добавил(а) место", obj)
            return redirect(obj)
    center = family.places.filter(lat__isnull=False, lon__isnull=False).aggregate(lat=Avg("lat"), lon=Avg("lon"))
    return render(request, "tree/place_form.html", {
        "form": form, "place": place, "center": (center["lat"], center["lon"]) if center["lat"] is not None else None})

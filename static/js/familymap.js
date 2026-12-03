/* Карта семьи: места и события (рождения, смерти, захоронения, свадьбы, фото), фильтр по линии родства,
   ползунок по годам и пути «рождение → смерть». Все данные уже в странице (#map-data), сервер не нагружается. */
(function () {
  "use strict";
  const M = window.FamilyMaps;
  const el = document.getElementById("family-map");
  if (!M || !el) return;
  const data = JSON.parse(document.getElementById("map-data").textContent);
  const people = new Map(data.people.map((p) => [p.id, p]));
  const places = new Map(data.places.map((p) => [p.id, p]));
  const TYPES = {
    birth: "Родились", life: "События жизни", death: "Умерли", burial: "Похоронены", union: "Свадьбы",
    photo: "Фото и документы",
  };
  const $ = (id) => document.getElementById(id);

  const map = M.baseMap(el, { fullPage: true });
  map.setView([50, 32], 4);
  const markers = L.layerGroup().addTo(map);
  const paths = L.layerGroup().addTo(map);

  // ---------------------------------------------------------------- состояние и URL
  const params = new URLSearchParams(location.search);
  const state = {
    types: new Set(Object.keys(TYPES)),
    line: data.line in { all: 1, self: 1, anc: 1, father: 1, mother: 1, desc: 1 } ? data.line : "all",
    person: people.has(data.focus) ? data.focus : (data.people[0] || {}).id,
    paths: params.get("paths") === "1",
    year: null,      // null — все годы, включая события без даты
  };

  const years = data.events.map((e) => e.y).filter(Number.isFinite);
  const minY = years.length ? Math.min(...years) : null;
  const maxY = years.length ? Math.max(...years) : null;

  // ---------------------------------------------------------------- родство
  const children = new Map();
  data.people.forEach((p) => [p.f, p.m].forEach((par) => {
    if (par) (children.get(par) || children.set(par, []).get(par)).push(p.id);
  }));
  function ancestors(start, into) {
    const stack = [start];
    while (stack.length) {
      const id = stack.pop();
      if (!id || into.has(id) || !people.has(id)) continue;
      into.add(id);
      const p = people.get(id);
      stack.push(p.f, p.m);
    }
    return into;
  }
  function descendants(start) {
    const out = new Set(), stack = [start];
    while (stack.length) {
      const id = stack.pop();
      if (out.has(id)) continue;
      out.add(id);
      (children.get(id) || []).forEach((c) => stack.push(c));
    }
    return out;
  }
  function whoSet() {
    const id = state.person, p = people.get(id);
    if (state.line === "all" || !p) return null;
    if (state.line === "self") return new Set([id]);
    if (state.line === "anc") return ancestors(id, new Set());
    if (state.line === "father") return ancestors(p.f, new Set([id]));
    if (state.line === "mother") return ancestors(p.m, new Set([id]));
    return descendants(id);
  }

  // ---------------------------------------------------------------- отбор событий
  function visibleEvents() {
    const who = whoSet();
    return data.events.filter((e) => state.types.has(e.t) &&
      (state.year === null || (e.y !== null && e.y <= state.year)) &&
      (!who || e.who.some((id) => who.has(id))));
  }

  // ---------------------------------------------------------------- всплывающее окно места
  function link(href, text) {
    const a = document.createElement("a");
    a.href = href;
    a.textContent = text;
    return a;
  }
  function personLink(id) {
    const p = people.get(id);
    return p ? link(p.url, p.name) : document.createTextNode("?");
  }
  function popup(place, evs) {
    const box = document.createElement("div");
    box.className = "fm-popup";
    const h = document.createElement("div");
    h.className = "fm-title";
    h.append(link(place.url, place.name));
    box.append(h);
    if (place.region) {
      const r = document.createElement("div");
      r.className = "muted small";
      r.textContent = place.region + (place.prec !== "exact" ? " · место примерное" : "");
      box.append(r);
    }
    Object.keys(TYPES).forEach((t) => {
      const list = evs.filter((e) => e.t === t).sort((a, b) => (a.y ?? 1e5) - (b.y ?? 1e5));
      if (!list.length) return;
      const sec = document.createElement("div");
      sec.className = "fm-sec";
      const head = document.createElement("div");
      head.className = "fm-head";
      head.textContent = `${TYPES[t]} · ${list.length}`;
      sec.append(head);
      const ul = document.createElement("ul");
      list.slice(0, 40).forEach((e) => {
        const li = document.createElement("li");
        if (t === "photo") {
          if (e.thumb) {
            const img = document.createElement("img");
            img.src = e.thumb;
            img.alt = "";
            img.loading = "lazy";
            li.append(img);
          }
          li.append(link(e.url, e.title));
        } else if (t === "union") {
          li.append(personLink(e.who[0]), " и ", personLink(e.who[1]));
        } else if (t === "life") {
          li.append(`${e.icon} `, personLink(e.who[0]), ": " + e.label);
        } else {
          li.append(personLink(e.who[0]));
        }
        if (e.d) {
          const d = document.createElement("span");
          d.className = "muted";
          d.textContent = ", " + e.d;
          li.append(d);
        }
        ul.append(li);
      });
      if (list.length > 40) {
        const li = document.createElement("li");
        li.append(link(place.url, `и ещё ${list.length - 40} — на странице места`));
        ul.append(li);
      }
      sec.append(ul);
      box.append(sec);
    });
    return box;
  }

  // ---------------------------------------------------------------- отрисовка
  const markerOf = new Map();
  function render(fit) {
    const evs = visibleEvents();
    const byPlace = new Map();
    evs.forEach((e) => (byPlace.get(e.pl) || byPlace.set(e.pl, []).get(e.pl)).push(e));
    const openId = [...markerOf].find(([, m]) => m.isPopupOpen())?.[0];
    markers.clearLayers();
    markerOf.clear();
    byPlace.forEach((list, id) => {
      const place = places.get(id);
      const n = list.length;
      const size = n >= 30 ? 40 : n >= 10 ? 34 : n >= 3 ? 28 : 24;
      const only = new Set(list.map((e) => e.t));
      const kind = only.size === 1 ? [...only][0] : "mixed";
      const icon = L.divIcon({
        className: `fm-pin fm-${kind}${place.prec !== "exact" ? " fm-approx" : ""}`,
        html: `<span>${n}</span>`, iconSize: [size, size], iconAnchor: [size / 2, size / 2],
      });
      const m = L.marker([place.lat, place.lon], { icon, title: place.name, riseOnHover: true });
      m.bindPopup(() => popup(place, list), { maxWidth: 320, minWidth: 220 });
      markers.addLayer(m);
      markerOf.set(id, m);
    });
    if (openId && markerOf.has(openId)) markerOf.get(openId).openPopup();
    drawPaths();
    const nPeople = new Set(evs.flatMap((e) => (e.t === "photo" ? [] : e.who))).size;
    $("map-summary").textContent = byPlace.size
      ? `Мест: ${byPlace.size} · людей: ${nPeople} · событий: ${evs.length}`
      : (data.places.length ? "Под условия ничего не попало" : "");
    if (fit && byPlace.size) {
      const b = L.latLngBounds([...byPlace.keys()].map((id) => [places.get(id).lat, places.get(id).lon]));
      map.fitBounds(b, { padding: [40, 40], maxZoom: 9 });
    }
  }

  // путь человека: рождение → события жизни (по годам) → смерть → захоронение
  const ORDER = { birth: 0, life: 1, union: 1, death: 2, burial: 3 };
  const routes = new Map();
  data.events.forEach((e) => {
    if (!(e.t in ORDER) || e.t === "union") return;
    const id = e.who[0];
    if (!routes.has(id)) routes.set(id, []);
    routes.get(id).push(e);
  });
  routes.forEach((list) => list.sort((a, b) =>
    (ORDER[a.t] === 1 && ORDER[b.t] === 1)
      ? (a.y ?? 1e5) - (b.y ?? 1e5)
      : ORDER[a.t] - ORDER[b.t] || (a.y ?? 1e5) - (b.y ?? 1e5)));

  function drawPaths() {
    paths.clearLayers();
    if (!state.paths) return;
    const who = whoSet();
    routes.forEach((list, id) => {
      if (who && !who.has(id)) return;
      const pts = [];
      list.forEach((e) => {
        if (state.year !== null && (e.y === null || e.y > state.year)) return;
        const pl = places.get(e.pl), last = pts[pts.length - 1];
        if (!last || last.id !== pl.id) pts.push(pl);
      });
      if (pts.length < 2) return;
      const p = people.get(id);
      L.polyline(pts.map((pl) => [pl.lat, pl.lon]), { className: `fm-path fm-path-${p.g}`, weight: 2 })
        .bindTooltip(`${p.name}: ${pts.map((pl) => pl.name).join(" → ")}`, { sticky: true })
        .addTo(paths);
      const end = pts[pts.length - 1];
      L.circleMarker([end.lat, end.lon], { radius: 3, className: `fm-path-end fm-path-${p.g}`, interactive: false })
        .addTo(paths);
    });
  }

  // ---------------------------------------------------------------- элементы управления
  const sel = $("map-person"), line = $("map-line");
  data.people.forEach((p) => sel.add(new Option(p.name + (p.years ? ` (${p.years})` : ""), p.id)));
  sel.value = state.person || "";
  line.value = state.line;
  sel.hidden = state.line === "all";
  $("map-paths").classList.toggle("on", state.paths);

  function syncUrl() {
    const q = new URLSearchParams();
    if (state.line !== "all") {
      q.set("line", state.line);
      q.set("person", (people.get(state.person) || {}).key || "");
    }
    if (state.paths) q.set("paths", "1");
    history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : ""));
  }

  document.querySelectorAll("#map-types button").forEach((b) => b.addEventListener("click", () => {
    b.classList.toggle("on");
    state.types[b.classList.contains("on") ? "add" : "delete"](b.dataset.type);
    render(false);
  }));
  line.addEventListener("change", () => {
    state.line = line.value;
    sel.hidden = state.line === "all";
    syncUrl();
    render(true);
  });
  sel.addEventListener("change", () => {
    state.person = +sel.value;
    syncUrl();
    render(true);
  });
  $("map-paths").addEventListener("click", (e) => {
    state.paths = !state.paths;
    e.currentTarget.classList.toggle("on", state.paths);
    syncUrl();
    drawPaths();
  });

  // ползунок по годам: крайнее правое положение — «все годы» (с событиями без даты)
  const range = $("map-year"), label = $("map-year-label"), play = $("map-play");
  let timer = null;
  function setYear(v, fromSlider) {
    state.year = v >= maxY + 1 ? null : v;
    if (!fromSlider) range.value = state.year === null ? maxY + 1 : state.year;
    label.textContent = state.year === null ? "все годы" : `по ${state.year} г.`;
    render(false);
  }
  function stop() {
    clearInterval(timer);
    timer = null;
    play.textContent = "▶";
  }
  if (minY !== null) {
    $("map-timeline").hidden = false;
    range.min = minY;
    range.max = maxY + 1;
    range.step = 1;
    range.value = maxY + 1;
    label.textContent = "все годы";
    range.addEventListener("input", () => { stop(); setYear(+range.value, true); });
    play.addEventListener("click", () => {
      if (timer) return stop();
      let y = state.year === null || state.year >= maxY ? minY : state.year;
      const step = Math.max(1, Math.round((maxY - minY) / 100));
      play.textContent = "❚❚";
      setYear(y);
      timer = setInterval(() => {
        y += step;
        if (y > maxY) { stop(); setYear(maxY + 1); return; }
        setYear(y);
      }, 120);
    });
  }

  render(true);
  // ?place=key — открыть место (ссылка со страницы места)
  const want = data.place && data.places.find((p) => p.key === data.place);
  if (want) {
    map.setView([want.lat, want.lon], 10);
    if (markerOf.has(want.id)) markerOf.get(want.id).openPopup();
  }
})();

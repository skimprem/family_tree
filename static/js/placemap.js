/* Карты мест (Leaflet): просмотр точки ([data-place-map]) и выбор точки в форме места ([data-place-picker]).
   Подложку браузер берёт у поставщика тайлов (настройки MAP_* → #map-config), сервер карту не рисует. */
(function () {
  "use strict";
  const cfgEl = document.getElementById("map-config");
  if (!cfgEl || !window.L) return;
  const cfg = JSON.parse(cfgEl.textContent);
  const RADIUS = { approx: 5000, region: 40000 };   // метры: круг неточности
  // Поставщики тайлов и Nominatim просят Referer; отдаём только адрес сайта, без пути страницы.
  const REFERRER = "strict-origin-when-cross-origin";

  const pin = L.divIcon({ className: "map-pin", html: "<span></span>", iconSize: [26, 26], iconAnchor: [13, 26] });

  function baseMap(el, opts) {
    const fullPage = opts && opts.fullPage;
    const map = L.map(el, { scrollWheelZoom: !!fullPage, worldCopyJump: true });
    L.tileLayer(cfg.tiles, { maxZoom: cfg.maxZoom, attribution: cfg.attribution, referrerPolicy: REFERRER })
      .addTo(map);
    map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
    if (!fullPage) {
      // в странице колесо масштабирует только после клика по карте — иначе прокрутка «застревает»
      map.on("click focus", () => map.scrollWheelZoom.enable());
      map.on("mouseout blur", () => map.scrollWheelZoom.disable());
    }
    return map;
  }
  window.FamilyMaps = { cfg, baseMap, pin, RADIUS };

  function fitArea(map, ll, precision) {
    map.setView(ll, 11);
    if (!RADIUS[precision]) return null;
    const area = L.circle(ll, { radius: RADIUS[precision], className: "map-area", interactive: false }).addTo(map);
    map.fitBounds(area.getBounds(), { maxZoom: 12 });
    return area;
  }

  // ---------------------------------------------------------------- просмотр
  document.querySelectorAll("[data-place-map]").forEach((el) => {
    const ll = L.latLng(+el.dataset.lat, +el.dataset.lon);
    const map = baseMap(el);
    fitArea(map, ll, el.dataset.precision);
    L.marker(ll, { icon: pin, keyboard: false, title: el.dataset.title || "" }).addTo(map);
  });

  // ---------------------------------------------------------------- маршрут жизни (профиль человека)
  document.querySelectorAll("[data-route-map]").forEach((el) => {
    const pts = JSON.parse(document.getElementById(el.dataset.routeMap).textContent);
    if (!pts.length) return;
    const map = baseMap(el);
    const line = [];
    pts.forEach((p) => {
      const last = line[line.length - 1];
      if (!last || last[0] !== p.lat || last[1] !== p.lon) line.push([p.lat, p.lon]);
    });
    if (line.length > 1) {
      L.polyline(line, { className: "route-line", weight: 3, interactive: false }).addTo(map);
    }
    const byPlace = new Map();
    pts.forEach((p, i) => {
      const k = p.lat + "," + p.lon;
      if (!byPlace.has(k)) byPlace.set(k, { p, items: [] });
      byPlace.get(k).items.push(Object.assign({ n: i + 1 }, p));
    });
    byPlace.forEach(({ p, items }) => {
      const nums = items.map((x) => x.n);
      const text = nums.length > 3 ? `${nums[0]}…${nums[nums.length - 1]}` : nums.join(",");
      const w = Math.max(24, 12 + 7 * text.length);
      const icon = L.divIcon({ className: "route-pin", html: `<span>${text}</span>`, iconSize: [w, 24] });
      const box = document.createElement("div");
      const a = document.createElement("a");
      a.href = p.url;
      a.textContent = p.name;
      a.className = "fm-title";
      box.append(a);
      const ol = document.createElement("ul");
      ol.className = "route-list";
      items.forEach((x) => {
        const li = document.createElement("li");
        li.textContent = `${x.n}. ${x.label}${x.when ? ", " + x.when : ""}`;
        ol.append(li);
      });
      box.append(ol);
      L.marker([p.lat, p.lon], { icon, title: p.name }).bindPopup(box, { maxWidth: 280 }).addTo(map);
    });
    if (line.length > 1) map.fitBounds(L.latLngBounds(line), { padding: [30, 30], maxZoom: 10 });
    else map.setView(line[0], 9);
  });

  // ---------------------------------------------------------------- выбор точки
  const picker = document.querySelector("[data-place-picker]");
  if (!picker) return;
  const input = document.getElementById(picker.dataset.input);
  const precision = document.getElementById(picker.dataset.precision);
  const field = (name) => document.getElementById("id_" + name);
  const map = baseMap(picker);
  let marker = null, area = null;

  function parse(text) {   // только десятичные; градусы с минутами разбирает сервер при сохранении
    let s = (text || "").trim();
    if (/^-?\d+,\d+[;\s]+-?\d+,\d+$/.test(s)) s = s.replace(/(\d),(\d)/g, "$1.$2");
    const m = s.match(/^(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)$/);
    if (!m) return null;
    const lat = +m[1], lon = +m[2];
    return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? L.latLng(lat, lon) : null;
  }
  const fmt = (x) => String(+x.toFixed(6));

  function drawArea() {
    if (area) { area.remove(); area = null; }
    const r = RADIUS[precision.value];
    if (marker && r) {
      area = L.circle(marker.getLatLng(), { radius: r, className: "map-area", interactive: false }).addTo(map);
    }
  }
  function setPoint(ll, opts) {
    ll = L.latLng(ll).wrap();
    if (!marker) {
      marker = L.marker(ll, { icon: pin, draggable: true, autoPan: true }).addTo(map);
      marker.on("dragend", () => { write(marker.getLatLng().wrap()); drawArea(); });
    } else {
      marker.setLatLng(ll);
    }
    if (opts && opts.write) write(ll);
    if (opts && opts.bounds) map.fitBounds(opts.bounds, { maxZoom: 14 });
    else if (opts && opts.move) map.setView(ll, Math.max(map.getZoom(), 11));
    drawArea();
  }
  function write(ll) { input.value = fmt(ll.lat) + ", " + fmt(ll.lng); }
  function clearPoint() {
    if (marker) { marker.remove(); marker = null; }
    drawArea();
    input.value = "";
  }

  map.on("click", (e) => setPoint(e.latlng, { write: true }));
  input.addEventListener("change", () => {
    const ll = parse(input.value);
    if (ll) setPoint(ll, { move: true });
  });
  input.addEventListener("keydown", (e) => {   // Enter в поле координат — показать точку, а не отправить форму
    if (e.key === "Enter") { e.preventDefault(); input.dispatchEvent(new Event("change")); }
  });
  precision.addEventListener("change", drawArea);
  const clearBtn = document.getElementById("geo-clear");
  if (clearBtn) clearBtn.addEventListener("click", clearPoint);

  const start = parse(input.value);
  if (start) {
    setPoint(start);
    map.setView(start, RADIUS[precision.value] ? 9 : 11);
  } else if (picker.dataset.centerLat) {   // центр уже отмеченных мест семьи
    map.setView([+picker.dataset.centerLat, +picker.dataset.centerLon], 5);
  } else {
    map.setView([50, 32], 4);
  }

  // ---------------------------------------------------------------- поиск по названию (Nominatim)
  const btn = document.getElementById("geo-search");
  const status = document.getElementById("geo-status");
  const results = document.getElementById("geo-results");
  if (!btn || !cfg.geocoder) return;
  btn.hidden = false;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  async function search(q) {
    const url = new URL(cfg.geocoder);
    url.search = new URLSearchParams({ q, format: "jsonv2", limit: "5", "accept-language": "ru,uk,be,pl,en" });
    const r = await fetch(url, { referrerPolicy: REFERRER, credentials: "omit" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  function show(list) {
    results.replaceChildren();
    list.forEach((item) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "geo-result";
      b.textContent = item.display_name;
      b.addEventListener("click", () => {
        const bb = (item.boundingbox || []).map(Number);   // [юг, север, запад, восток]
        const bounds = bb.length === 4 ? L.latLngBounds([bb[0], bb[2]], [bb[1], bb[3]]) : null;
        setPoint([+item.lat, +item.lon], { write: true, move: true, bounds });
        results.querySelectorAll(".geo-result").forEach((x) => x.classList.toggle("active", x === b));
        status.textContent = "Точка поставлена — при необходимости передвиньте маркер";
      });
      results.append(b);
    });
  }

  btn.addEventListener("click", async () => {
    const region = field("region").value.trim();
    const queries = [field("name").value.trim(), field("orig_name").value.trim()]
      .filter((x, i, a) => x && a.indexOf(x) === i)
      .map((n) => (region ? n + ", " + region : n));
    if (!queries.length) { status.textContent = "Сначала введите название"; return; }
    btn.disabled = true;
    status.textContent = "Ищу…";
    results.replaceChildren();
    try {
      let found = [];
      for (let i = 0; i < queries.length && !found.length; i++) {
        if (i) await sleep(1100);   // правила Nominatim: не чаще одного запроса в секунду
        found = await search(queries[i]);
      }
      if (!found.length && region) {
        await sleep(1100);
        found = await search(queries[0].split(", ")[0]);
      }
      status.textContent = found.length
        ? "Выберите подходящий вариант:"
        : "Не нашлось. Исчезнувшие сёла и старые названия карта часто не знает — поставьте точку вручную.";
      show(found);
    } catch (err) {
      status.textContent = "Поиск сейчас недоступен — поставьте точку на карте вручную.";
    } finally {
      setTimeout(() => { btn.disabled = false; }, 1100);
    }
  });
})();

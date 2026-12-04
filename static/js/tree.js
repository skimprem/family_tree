// Визуализация древа: SVG без внешних библиотек.
// Сервер отдаёт всё древо одним JSON (tree.json), раскладку считает браузер.
// Режимы: «песочные часы» (предки вверх, потомки с супругами вниз), «потомки», «веер предков».
(() => {
  const wrap = document.getElementById("tree");
  if (!wrap) return;
  const NS = "http://www.w3.org/2000/svg";
  const W = 184, H = 66, HG = 20, CG = 14, VG = 58, ROW = H + VG;

  const state = {
    people: new Map(), children: new Map(), partners: new Map(),
    focus: Number(wrap.dataset.focus) || null, view: wrap.dataset.view || "hourglass",
    up: +(localStorage.getItem("tree-up") || 4), down: +(localStorage.getItem("tree-down") || 3),
    canEdit: false, t: { x: 0, y: 0, k: 1 },
    orig: localStorage.getItem("tree-orig") === "1",  // имена в оригинале (где они заданы)
    kin: null,         // режим «Родство»: { a, b, lines, path, saved }
    placed: new Map(), // id → {x, y} карточек, нарисованных сейчас
  };
  // Подписи с учётом переключателя «в оригинале»; если оригинала нет — обычное написание
  const nm = (p) => (state.orig && p.oname) || p.name;
  const sn = (p) => (state.orig && p.osurname) || p.surname;
  const tip = (p) => `${p.full}${p.ofull ? " / " + p.ofull : ""}${p.years ? " (" + p.years + ")" : ""}`;
  const upSel = document.getElementById("gen-up"), downSel = document.getElementById("gen-down");
  upSel.value = state.up; downSel.value = state.down;

  // ---------- svg ----------
  const svg = el("svg", { "aria-label": "Семейное древо" });
  svg.innerHTML = `<defs><clipPath id="clip-circle" clipPathUnits="objectBoundingBox"><circle cx=".5" cy=".5" r=".5"/></clipPath></defs>`;
  const viewport = el("g");
  viewport.style.transformOrigin = "0 0";
  const linksG = el("g"), kinG = el("g", { class: "kin-layer" }), cardsG = el("g");
  viewport.append(linksG, kinG, cardsG);
  svg.append(viewport);
  wrap.prepend(svg);
  const panel = wrap.querySelector(".tree-panel");
  // для выгрузки в PDF (static/js/treepdf.js): то, что сейчас нарисовано, и о ком древо
  window.FamilyTree = {
    svg, viewport, cardWidth: W,
    current: () => ({ view: state.view, person: state.people.get(state.focus), orig: state.orig }),
  };

  function el(tag, attrs = {}, text) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    return n;
  }
  const gcls = (p) => (p && p.g === "M" ? "male" : p && p.g === "F" ? "female" : "unknown");
  const cut = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s || "");
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // ---------- данные ----------
  const kinParam = new URLSearchParams(location.search).get("kin");   // читаем до первой отрисовки: она меняет URL
  fetch(wrap.dataset.src, { headers: { Accept: "application/json" } })
    .then((r) => r.json())
    .then((data) => {
      state.canEdit = data.can_edit;
      for (const p of data.people) {
        state.people.set(p.id, p);
        for (const par of [p.f, p.m]) if (par) push(state.children, par, p.id);
      }
      for (const [a, b, divorced] of data.unions) {
        push(state.partners, a, { id: b, divorced });
        push(state.partners, b, { id: a, divorced });
      }
      if (!state.people.has(state.focus)) state.focus = data.root || (data.people[0] && data.people[0].id);
      const origBtn = document.getElementById("orig-toggle");
      if (origBtn && data.people.some((p) => p.oname || p.osurname)) {
        origBtn.hidden = false;
        origBtn.classList.toggle("on", state.orig);
        origBtn.addEventListener("click", () => {
          state.orig = !state.orig;
          localStorage.setItem("tree-orig", state.orig ? "1" : "0");
          origBtn.classList.toggle("on", state.orig);
          render(false);
        });
      }
      if (state.focus) render(true);
      // ?kin=a,b — открыть сразу с подсвеченной цепочкой (ссылка со страницы «Родство»)
      if (kinParam) {
        const byKey = new Map([...state.people.values()].map((p) => [p.key, p.id]));
        const [ka, kb] = kinParam.split(",").map((k) => byKey.get(k));
        if (ka) { kinStart(ka); if (kb) kinPick(kb); }
      }
    });
  function push(map, k, v) { (map.get(k) || map.set(k, []).get(k)).push(v); }
  const kids = (id) => state.children.get(id) || [];
  const partnersOf = (id) => (state.partners.get(id) || []).filter((x) => state.people.has(x.id));

  // ---------- раскладка потомков ----------
  function measureDesc(id, depth, maxDepth, path) {
    const p = state.people.get(id);
    const parts = partnersOf(id);
    // Порядок в «ячейке» пары: муж слева, жена справа; второй и следующие супруги — справа от человека
    let unit;
    if (parts.length === 0) unit = [id];
    else if (parts.length === 1) unit = p.g === "F" ? [parts[0].id, id] : [id, parts[0].id];
    else unit = [parts[0].id, id, ...parts.slice(1).map((x) => x.id)];
    const node = { id, unit, divorced: new Map(parts.map((x) => [x.id, x.divorced])), groups: [], hidden: 0 };
    const all = kids(id).filter((c) => !path.has(c));
    const partnerIds = new Set(parts.map((x) => x.id));
    const groupOf = (other) => all.filter((c) => {
      const ch = state.people.get(c);
      const second = ch.f === id ? ch.m : ch.f;
      return other === null ? !partnerIds.has(second) : second === other;
    });
    for (const member of unit) {
      const list = groupOf(member === id ? null : member);
      if (!list.length) continue;
      if (depth >= maxDepth) { node.hidden += list.length; continue; }
      const next = new Set(path).add(id);
      node.groups.push({ with: member === id ? null : member, nodes: list.map((c) => measureDesc(c, depth + 1, maxDepth, next)) });
    }
    node.unitW = unit.length * W + (unit.length - 1) * CG;
    const childNodes = node.groups.flatMap((g) => g.nodes);
    node.childrenW = childNodes.reduce((s, n) => s + n.w, 0) + Math.max(0, childNodes.length - 1) * HG;
    node.w = Math.max(node.unitW, node.childrenW);
    return node;
  }

  function placeDesc(node, left, level, out) {
    const y = level * ROW;
    const unitLeft = left + (node.w - node.unitW) / 2;
    const xs = new Map();
    node.unit.forEach((id, i) => {
      const x = unitLeft + i * (W + CG);
      xs.set(id, x + W / 2);
      out.cards.push({ id, x, y, partner: id !== node.id, hiddenDown: id === node.id ? node.hidden : 0 });
    });
    const me = xs.get(node.id);
    // линии супругов
    for (const id of node.unit) {
      if (id === node.id) continue;
      const a = Math.min(me, xs.get(id)), b = Math.max(me, xs.get(id));
      const far = Math.abs(node.unit.indexOf(id) - node.unit.indexOf(node.id)) > 1;
      const yy = far ? y + H + 7 : y + H / 2;
      out.links.push({ d: far ? `M${a} ${y + H}V${yy}H${b}V${y + H}` : `M${a + W / 2} ${yy}H${b - W / 2}`, cls: "union" + (node.divorced.get(id) ? " divorced" : "") });
    }
    let cx = left + (node.w - node.childrenW) / 2;
    const ng = node.groups.length;
    node.groups.forEach((g, gi) => {
      const anchorX = g.with === null ? me : (me + xs.get(g.with)) / 2;
      const far = g.with !== null && Math.abs(node.unit.indexOf(g.with) - node.unit.indexOf(node.id)) > 1;
      const anchorY = g.with === null ? y + H : far ? y + H + 7 : y + H / 2;
      const busY = y + H + VG / 2 + (gi - (ng - 1) / 2) * 7;
      const centers = g.nodes.map((n) => { const c = placeDesc(n, cx, level + 1, out); cx += n.w + HG; return c; });
      const lo = Math.min(anchorX, ...centers), hi = Math.max(anchorX, ...centers);
      let d = `M${anchorX} ${anchorY}V${busY}M${lo} ${busY}H${hi}`;
      for (const c of centers) d += `M${c} ${busY}V${(level + 1) * ROW}`;
      out.links.push({ d });
    });
    return me;
  }

  // ---------- раскладка предков ----------
  function measureAnc(id, depth, maxDepth) {
    const p = state.people.get(id);
    const node = { id, f: null, m: null, hiddenUp: false };
    const has = (x) => x && state.people.has(x);
    if (depth < maxDepth) {
      if (has(p.f)) node.f = measureAnc(p.f, depth + 1, maxDepth);
      if (has(p.m)) node.m = measureAnc(p.m, depth + 1, maxDepth);
    } else node.hiddenUp = has(p.f) || has(p.m);
    node.parentsW = (node.f ? node.f.w : 0) + (node.m ? node.m.w : 0) + (node.f && node.m ? HG : 0);
    node.w = Math.max(W, node.parentsW);
    return node;
  }

  function placeAnc(node, left, level, out, isRoot) {
    const y = level * ROW;
    let center = left + node.w / 2;
    if (node.f || node.m) {
      let pl = left + (node.w - node.parentsW) / 2;
      const fx = node.f ? placeAnc(node.f, pl, level - 1, out) : null;
      if (node.f) pl += node.f.w + HG;
      const mx = node.m ? placeAnc(node.m, pl, level - 1, out) : null;
      center = fx !== null && mx !== null ? (fx + mx) / 2 : fx ?? mx;
      const py = (level - 1) * ROW;
      if (fx !== null && mx !== null) {
        const div = (state.partners.get(node.f.id) || []).find((x) => x.id === node.m.id);
        out.links.push({ d: `M${fx + W / 2} ${py + H / 2}H${mx - W / 2}`, cls: "union" + (div && div.divorced ? " divorced" : "") });
        out.links.push({ d: `M${center} ${py + H / 2}V${y}` });
      } else {
        out.links.push({ d: `M${center} ${py + H}V${y}` });
      }
    }
    if (!isRoot) out.cards.push({ id: node.id, x: center - W / 2, y, hiddenUp: node.hiddenUp });
    else out.rootHiddenUp = node.hiddenUp;
    return center;
  }

  function layoutTree() {
    const out = { cards: [], links: [] };
    const desc = measureDesc(state.focus, 0, state.down, new Set());
    const focusX = placeDesc(desc, 0, 0, out);
    if (state.view === "hourglass" && state.up > 0) {
      const anc = { cards: [], links: [] };
      const a = measureAnc(state.focus, 0, state.up);
      const ax = placeAnc(a, 0, 0, anc, true);
      const dx = focusX - ax;
      for (const c of anc.cards) { c.x += dx; out.cards.push(c); }
      for (const l of anc.links) out.links.push({ ...l, d: shiftPath(l.d, dx) });
      const fc = out.cards.find((c) => c.id === state.focus);
      if (fc) fc.hiddenUp = anc.rootHiddenUp;
    } else {
      const fc = out.cards.find((c) => c.id === state.focus);
      const p = state.people.get(state.focus);
      if (fc) fc.hiddenUp = !!((p.f && state.people.has(p.f)) || (p.m && state.people.has(p.m)));
    }
    return out;
  }
  // сдвинуть все X-координаты пути (команды M x y, H x, V y)
  function shiftPath(d, dx) {
    return d.replace(/([MH])(-?[\d.]+)/g, (_, c, x) => c + (+x + dx));
  }

  // ---------- отрисовка карточек ----------
  function drawCard(c) {
    const p = state.people.get(c.id);
    const cls = gcls(p);
    const g = el("g", { class: `pcard ${cls}${c.id === state.focus ? " focus" : ""}${p.living ? "" : " deceased"}`,
      transform: `translate(${c.x},${c.y})`, "data-id": c.id, tabindex: 0, role: "button" });
    g.append(el("title", {}, tip(p)));
    g.append(el("rect", { class: "box", width: W, height: H, rx: 10 }));
    g.append(el("rect", { class: `stripe ${cls}`, x: 0, y: 10, width: 4, height: H - 20, rx: 2 }));
    if (p.img) {
      g.append(el("circle", { class: `ph-bg ${cls}`, cx: 37, cy: H / 2, r: 24 }));
      g.append(el("image", { href: p.img, x: 13, y: H / 2 - 24, width: 48, height: 48, "clip-path": "url(#clip-circle)", preserveAspectRatio: "xMidYMid slice" }));
    } else {
      g.append(el("circle", { class: `ph-bg ${cls}`, cx: 37, cy: H / 2, r: 24 }));
      g.append(el("text", { class: "initial", x: 37, y: H / 2 + 7, "text-anchor": "middle" }, (nm(p) || sn(p) || "?").charAt(0).toUpperCase()));
    }
    // data-text — полная подпись: при выгрузке в PDF её заново подгоняют под шрифт PDF
    g.append(el("text", { class: "name fit", x: 70, y: 22, "data-text": nm(p) || "" }, nm(p) || ""));
    g.append(el("text", { class: "surname fit", x: 70, y: 39, "data-text": sn(p) || "" }, sn(p) || ""));
    g.append(el("text", { class: "years", x: 70, y: 56 }, p.years || ""));
    if (c.hiddenUp) marker(g, W / 2, -1, "▲", "Показать предков", p.f || p.m);
    if (c.hiddenDown) marker(g, W / 2, H + 1, `▼ ${c.hiddenDown}`, "Показать потомков", c.id);
    return g;
  }
  // обрезать имена по реальной ширине шрифта текущей темы
  function fitTexts(max) {
    for (const t of cardsG.querySelectorAll("text.fit")) {
      if (t.getComputedTextLength() <= max) continue;
      let s = t.textContent;
      while (s.length > 2 && t.getComputedTextLength() > max) { s = s.slice(0, -1); t.textContent = s + "…"; }
    }
  }
  function marker(g, x, y, label, title, target) {
    const m = el("g", { class: "more", "data-go": target, transform: `translate(${x},${y})` });
    m.append(el("title", {}, title));
    const w = label.length > 1 ? 34 : 22;
    m.append(el("rect", { class: "more", x: -w / 2, y: -8, width: w, height: 16, rx: 8 }));
    m.append(el("text", { class: "more-t", x: 0, y: 4, "text-anchor": "middle" }, label));
    g.append(m);
  }

  // ---------- веер предков ----------
  function drawFan() {
    const gens = Math.min(Math.max(state.up, 2), 8);
    const r0 = 74, ring = (g) => (g <= 3 ? 88 : g <= 5 ? 104 : 120);
    const radius = [r0];
    for (let g = 1; g <= gens; g++) radius.push(radius[g - 1] + ring(g));
    const span = (240 * Math.PI) / 180, start = -Math.PI / 2 - span / 2;
    // ahnentafel: 1 — центр, у n отец 2n, мать 2n+1
    const byNum = new Map([[1, state.focus]]);
    for (let n = 1; n < 2 ** gens; n++) {
      const p = state.people.get(byNum.get(n));
      if (!p) continue;
      if (p.f && state.people.has(p.f)) byNum.set(2 * n, p.f);
      if (p.m && state.people.has(p.m)) byNum.set(2 * n + 1, p.m);
    }
    const fan = el("g", { class: "fan" });
    for (let g = gens; g >= 1; g--) {
      const count = 2 ** g, r1 = radius[g - 1], r2 = radius[g];
      for (let j = 0; j < count; j++) {
        const n = count + j, id = byNum.get(n), p = id && state.people.get(id);
        if (!p && !byNum.get(n >> 1)) continue; // не рисуем пустоты за пустотами
        const a1 = start + (j * span) / count, a2 = start + ((j + 1) * span) / count;
        const path = el("path", { d: arc(r1, r2, a1, a2), class: p ? gcls(p) : "empty", "data-id": p ? id : null });
        if (p) path.append(el("title", {}, tip(p)));
        fan.append(path);
        if (p) fanText(fan, p, g, r1, r2, a1, a2);
      }
    }
    const c = state.people.get(state.focus);
    fan.append(el("circle", { r: r0 - 3, class: gcls(c), "data-id": c.id, style: "stroke:var(--focus);stroke-width:3;fill:var(--surface);cursor:pointer" }));
    fan.append(el("text", { y: -6, "text-anchor": "middle", "font-size": 15, "font-weight": 600 }, cut(nm(c), 16)));
    fan.append(el("text", { y: 12, "text-anchor": "middle", "font-size": 13 }, cut(sn(c), 18)));
    fan.append(el("text", { y: 30, "text-anchor": "middle", "font-size": 12, fill: "var(--muted)" }, c.years || ""));
    cardsG.append(fan);
  }
  function arc(r1, r2, a1, a2) {
    const p = (r, a) => `${(r * Math.cos(a)).toFixed(1)} ${(r * Math.sin(a)).toFixed(1)}`;
    const large = a2 - a1 > Math.PI ? 1 : 0;
    return `M${p(r1, a1)}L${p(r2, a1)}A${r2} ${r2} 0 ${large} 1 ${p(r2, a2)}L${p(r1, a2)}A${r1} ${r1} 0 ${large} 0 ${p(r1, a1)}Z`;
  }
  function fanText(fan, p, g, r1, r2, a1, a2) {
    const mid = (a1 + a2) / 2, rm = (r1 + r2) / 2;
    const deg = (mid * 180) / Math.PI;
    const arcLen = rm * (a2 - a1);
    const t = el("g");
    const lines = [cut(nm(p), 14), cut(sn(p), 14), p.years || ""];
    if (g <= 3 && arcLen > 90) {
      // поперёк радиуса, «по дуге»
      let rot = deg + 90;
      if (rot > 90 && rot < 270) rot -= 180;
      t.setAttribute("transform", `translate(${rm * Math.cos(mid)},${rm * Math.sin(mid)}) rotate(${rot})`);
      lines.forEach((s, i) => t.append(el("text", { y: (i - 1) * 14 + 4, "text-anchor": "middle", "font-size": i === 2 ? 10.5 : 12, "font-weight": i === 0 ? 600 : 400 }, s)));
    } else {
      // вдоль радиуса
      let rot = deg, flip = rot > 90 || rot < -90;
      if (flip) rot += 180;
      t.setAttribute("transform", `translate(${rm * Math.cos(mid)},${rm * Math.sin(mid)}) rotate(${rot})`);
      const fs = arcLen < 24 ? 8.5 : arcLen < 40 ? 10 : 11;
      const show = arcLen < 24 ? [lines[0]] : arcLen < 40 ? [lines[0], lines[1]] : lines;
      show.forEach((s, i) => t.append(el("text", { y: (i - (show.length - 1) / 2) * (fs + 2) + fs / 3, "text-anchor": "middle", "font-size": fs, "font-weight": i === 0 ? 600 : 400 }, s)));
    }
    fan.append(t);
  }

  // ---------- общий рендер ----------
  let centerTimer = null;
  function render(fit, anchor) {
    clearTimeout(centerTimer);
    linksG.replaceChildren();
    cardsG.replaceChildren();
    state.placed.clear();
    if (!state.focus) return;
    if (state.view === "fan") drawFan();
    else {
      const out = layoutTree();
      for (const l of out.links) linksG.append(el("path", { d: l.d, class: "link " + (l.cls || "") }));
      for (const c of out.cards) {
        cardsG.append(drawCard(c));
        if (!state.placed.has(c.id)) state.placed.set(c.id, { x: c.x, y: c.y });
      }
      fitTexts(W - 78);
    }
    drawKin();
    document.querySelectorAll("#view-seg button").forEach((b) => b.classList.toggle("on", b.dataset.view === state.view));
    upSel.disabled = state.view === "descendants";
    downSel.disabled = state.view === "fan";
    const p = state.people.get(state.focus);
    const url = new URL(location.href);
    url.searchParams.set("focus", p.key);
    url.searchParams.set("view", state.view);
    if (state.kin) url.searchParams.set("kin", [state.kin.a, state.kin.b].filter(Boolean).map((id) => state.people.get(id).key).join(","));
    else url.searchParams.delete("kin");
    history.replaceState(null, "", url);
    if (state.kin) kinPanel(); else showPanel(p);
    if (fit) fitView(false);
    else if (anchor && state.view !== "fan" && keepUnder(state.focus, anchor)) {
      // карточка осталась под курсором — сдвигаем к центру чуть позже (успеет второй клик)
      centerTimer = setTimeout(() => centerOn(state.focus, true), 320);
    } else centerOn(state.focus, true);
  }
  // Поставить карточку человека в ту же точку экрана, где был клик
  function keepUnder(id, anchor) {
    const card = cardsG.querySelector(`.pcard[data-id="${id}"]`);
    if (!card) return false;
    const m = /translate\(([-\d.]+),([-\d.]+)\)/.exec(card.getAttribute("transform"));
    const r = wrap.getBoundingClientRect();
    state.t.x = anchor.x - r.left - (+m[1] + W / 2) * state.t.k;
    state.t.y = anchor.y - r.top - (+m[2] + H / 2) * state.t.k;
    apply(false);
    return true;
  }

  function showPanel(p) {
    if (!panel) return;
    const add = state.canEdit ? `<div class="small muted" style="margin-top:.6rem">Добавить:</div><div class="row" style="gap:.3rem">
      ${!p.f ? `<a class="btn small" href="${wrap.dataset.newUrl}?rel=father&of=${p.key}">отца</a>` : ""}
      ${!p.m ? `<a class="btn small" href="${wrap.dataset.newUrl}?rel=mother&of=${p.key}">мать</a>` : ""}
      <a class="btn small" href="${wrap.dataset.newUrl}?rel=partner&of=${p.key}">супруга(у)</a>
      <a class="btn small" href="${wrap.dataset.newUrl}?rel=child&of=${p.key}">ребёнка</a></div>` : "";
    panel.innerHTML = `<div class="card"><button class="close" title="Скрыть">×</button>
      <div class="row" style="flex-wrap:nowrap">${p.img ? `<img class="avatar" src="${esc(p.img)}" alt="" style="width:56px;height:56px">` : `<span class="avatar ${gcls(p)}" style="width:56px;height:56px;font-size:1.4rem">${esc((p.name || p.surname || "?").charAt(0))}</span>`}
      <div><b>${esc(p.full)}</b>${p.ofull ? `<div class="small">${esc(p.ofull)}</div>` : ""}<div class="muted small">${esc(p.years)}</div></div></div>
      <div class="row" style="margin-top:.6rem"><a class="btn small primary" href="${esc(p.url)}">Открыть профиль</a>
      <a class="btn small" href="${wrap.dataset.kinUrl}?${wrap.dataset.me && wrap.dataset.me !== p.key ? `a=${encodeURIComponent(wrap.dataset.me)}&b=` : "a="}${encodeURIComponent(p.key)}" title="Кем приходится — вам или другому человеку">Родство</a></div>${add}</div>`;
    panel.hidden = false;
    panel.querySelector(".close").onclick = () => { panel.hidden = true; };
  }

  // ---------- навигация: сдвиг и масштаб ----------
  function apply(animate) {
    viewport.style.transition = animate ? "transform .35s ease" : "none";
    viewport.style.transform = `translate(${state.t.x}px,${state.t.y}px) scale(${state.t.k})`;
  }
  function fitView(animate) {
    const b = viewport.getBBox();
    if (!b.width) return;
    const r = wrap.getBoundingClientRect();
    const k = Math.min(r.width / (b.width + 80), r.height / (b.height + 80), 1.1);
    state.t = { k: Math.max(k, 0.15), x: r.width / 2 - (b.x + b.width / 2) * Math.max(k, 0.15), y: r.height / 2 - (b.y + b.height / 2) * Math.max(k, 0.15) };
    // если всё мелко — лучше показать центр крупно
    if (k < 0.45) return centerOn(state.focus, animate, 0.7);
    apply(animate);
  }
  function centerOn(id, animate, k) {
    const r = wrap.getBoundingClientRect();
    if (k) state.t.k = k;
    if (state.view === "fan") {
      state.t.x = r.width / 2; state.t.y = r.height * 0.62;
    } else {
      const card = cardsG.querySelector(`.pcard[data-id="${id}"]`);
      if (!card) return fitView(animate);
      const m = /translate\(([-\d.]+),([-\d.]+)\)/.exec(card.getAttribute("transform"));
      state.t.x = r.width / 2 - (+m[1] + W / 2) * state.t.k;
      state.t.y = r.height / 2 - (+m[2] + H / 2) * state.t.k;
    }
    apply(animate);
  }
  function zoom(factor, cx, cy) {
    const r = wrap.getBoundingClientRect();
    cx = cx ?? r.width / 2; cy = cy ?? r.height / 2;
    const k = Math.min(3, Math.max(0.1, state.t.k * factor));
    state.t.x = cx - ((cx - state.t.x) * k) / state.t.k;
    state.t.y = cy - ((cy - state.t.y) * k) / state.t.k;
    state.t.k = k;
    apply(false);
  }

  const pointers = new Map();
  let drag = null, moved = false, pinch = null;
  wrap.addEventListener("pointerdown", (e) => {
    if (e.target.closest(".tree-zoom, .tree-panel")) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    // Указатель захватываем только когда начнётся перетаскивание: захват сразу
    // перенаправил бы click на контейнер, и клик по карточке не доходил бы до неё.
    moved = false;
    if (pointers.size === 1) drag = { x: e.clientX, y: e.clientY, tx: state.t.x, ty: state.t.y };
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), k: state.t.k };
      for (const id of pointers.keys()) wrap.setPointerCapture(id);
      drag = null;
    }
  });
  wrap.addEventListener("pointermove", (e) => {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch && pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      const r = wrap.getBoundingClientRect();
      zoom((pinch.k * Math.hypot(a.x - b.x, a.y - b.y)) / pinch.d / state.t.k, (a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top);
      moved = true;
    } else if (drag) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!moved && Math.abs(dx) + Math.abs(dy) > 4) {
        moved = true;
        wrap.classList.add("dragging");
        wrap.setPointerCapture(e.pointerId);
      }
      if (!moved) return;
      state.t.x = drag.tx + dx; state.t.y = drag.ty + dy;
      apply(false);
    }
  });
  const up = (e) => {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    if (!pointers.size) { drag = null; wrap.classList.remove("dragging"); }
  };
  wrap.addEventListener("pointerup", up);
  wrap.addEventListener("pointercancel", up);
  wrap.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = wrap.getBoundingClientRect();
    zoom(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015)), e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });

  // Клик по карточке — сделать человека центром; второй клик по нему же в течение 0,5 с — открыть профиль.
  // Штатный dblclick не годится: после первого клика древо перестраивается и карточка уезжает к центру.
  let lastClick = { id: null, t: 0 };
  svg.addEventListener("click", (e) => {
    if (moved) return;
    const go = e.target.closest("[data-go]");
    const card = go || e.target.closest("[data-id]");
    if (!card) return;
    const id = Number(go ? go.dataset.go : card.dataset.id);
    if (!state.people.has(id)) return;
    if (state.kin && !go) return kinPick(id);
    const now = Date.now();
    if (!go && lastClick.id === id && now - lastClick.t < 500) {
      location.href = state.people.get(id).url;
      return;
    }
    lastClick = { id, t: now };
    if (id === state.focus && !go) return showPanel(state.people.get(id));
    const r = card.getBoundingClientRect();
    state.focus = id;
    render(false, go ? null : { x: r.left + r.width / 2, y: r.top + r.height / 2 });
  });
  svg.addEventListener("keydown", (e) => {
    const card = e.target.closest("[data-id]");
    if (card && e.key === "Enter") { state.focus = Number(card.dataset.id); render(false); }
  });

  wrap.querySelector(".tree-zoom").addEventListener("click", (e) => {
    const b = e.target.closest("[data-zoom]");
    if (!b) return;
    ({ in: () => zoom(1.25), out: () => zoom(0.8), fit: () => fitView(true), center: () => centerOn(state.focus, true) })[b.dataset.zoom]();
  });
  document.getElementById("view-seg").addEventListener("click", (e) => {
    const b = e.target.closest("[data-view]");
    if (!b || !state.focus) return;
    if (state.kin && b.dataset.view === "fan") { state.kin.saved = null; kinStop(); }
    state.view = b.dataset.view;
    render(true);
  });
  for (const [sel, key] of [[upSel, "up"], [downSel, "down"]]) {
    sel.addEventListener("change", () => {
      state[key] = +sel.value;
      localStorage.setItem("tree-" + key, sel.value);
      if (state.focus) render(true);
    });
  }

  // ---------- режим «Родство»: два человека, название и подсвеченная цепочка ----------
  const kinBtn = document.getElementById("kin-toggle");
  function kinStart(a) {
    if (!state.kin) {
      state.kin = { a: null, b: null, lines: null, path: [], saved: { focus: state.focus, view: state.view, down: state.down } };
      if (state.view === "fan") state.view = "hourglass";
    }
    const me = Number(wrap.dataset.meId) || null;
    Object.assign(state.kin, { a: a ?? (me && state.people.has(me) ? me : null), b: null, lines: null, path: [] });
    kinBtn.classList.add("on");
    render(false);
  }
  function kinStop() {
    const saved = state.kin && state.kin.saved;
    state.kin = null;
    kinBtn.classList.remove("on");
    kinG.replaceChildren();
    if (saved) {
      Object.assign(state, saved);
      downSel.value = state.down;
    }
    render(true);
  }
  function kinPick(id) {
    const k = state.kin;
    if (!k.a || id === k.a) {
      Object.assign(k, { a: id, b: null, lines: null, path: [] });
      return render(false);
    }
    Object.assign(k, { b: id, lines: null, path: [] });
    drawKin();
    kinPanel();
    const key = (x) => encodeURIComponent(state.people.get(x).key);
    fetch(`${wrap.dataset.kinUrl}?a=${key(k.a)}&b=${key(id)}`, { headers: { Accept: "application/json" } })
      .then((r) => r.json())
      .then((data) => {
        if (state.kin !== k || k.b !== id) return;      // пока ждали, выбрали другого
        k.lines = data.lines;
        k.url = data.url;
        k.path = (data.lines[0] && data.lines[0].path.filter((x) => state.people.has(x))) || [];
        kinShow();
      })
      .catch(() => { k.lines = []; k.error = true; kinPanel(); });
  }
  // уровень поколения по цепочке: вверх к родителю +1, вниз к ребёнку −1, к супругу 0
  function kinLevels(path) {
    const lev = [0];
    for (let i = 1; i < path.length; i++) {
      const prev = state.people.get(path[i - 1]), cur = path[i];
      const step = prev.f === cur || prev.m === cur ? 1 : [state.people.get(cur).f, state.people.get(cur).m].includes(path[i - 1]) ? -1 : 0;
      lev.push(lev[i - 1] + step);
    }
    return lev;
  }
  // показать цепочку: если не вся на экране — «потомки» от старшего в цепочке, с нужным числом поколений
  function kinShow() {
    const path = state.kin.path;
    if (path.length && !path.every((id) => state.placed.has(id))) {
      const lev = kinLevels(path);
      const order = path.map((id, i) => ({ id, l: lev[i] })).sort((x, y) => y.l - x.l);
      const keep = { focus: state.focus, view: state.view, down: state.down };
      let best = null;
      for (const { id, l } of order) {
        state.focus = id;
        state.view = "descendants";
        state.down = Math.min(9, Math.max(1, l - Math.min(...lev)));
        const ids = new Set(layoutTree().cards.map((c) => c.id));
        const n = path.filter((x) => ids.has(x)).length;
        if (!best || n > best.n) best = { n, focus: id, down: state.down };
        if (n === path.length) break;
      }
      Object.assign(state, keep);
      if (best && best.n > path.filter((x) => state.placed.has(x)).length) {
        Object.assign(state, { focus: best.focus, view: "descendants", down: best.down });
        downSel.value = state.down;
      }
    }
    render(false);
    kinFit();
  }
  function kinFit() {
    const pts = state.kin.path.map((id) => state.placed.get(id)).filter(Boolean);
    if (pts.length < 2) return;
    const x0 = Math.min(...pts.map((p) => p.x)), x1 = Math.max(...pts.map((p) => p.x)) + W;
    const y0 = Math.min(...pts.map((p) => p.y)), y1 = Math.max(...pts.map((p) => p.y)) + H;
    const r = wrap.getBoundingClientRect();
    // справа панель (на широком экране) или снизу (на телефоне) — центрируем в оставшейся части
    const side = panel && !panel.hidden && r.width > 760 ? panel.offsetWidth + 24 : 0;
    const bottom = panel && !panel.hidden && !side ? panel.offsetHeight + 16 : 0;
    const w = r.width - side, h = r.height - bottom;
    const k = Math.max(0.2, Math.min(1.1, w / (x1 - x0 + 80), h / (y1 - y0 + 80)));
    state.t = { k, x: w / 2 - ((x0 + x1) / 2) * k, y: h / 2 - ((y0 + y1) / 2) * k };
    apply(true);
  }
  function drawKin() {
    kinG.replaceChildren();
    const k = state.kin;
    cardsG.classList.toggle("kin-dim", !!(k && k.path.length));
    if (kinBtn) kinBtn.classList.toggle("on", !!k);
    if (!k) return;
    const on = new Set(k.path);
    for (const card of cardsG.querySelectorAll(".pcard")) {
      const id = Number(card.dataset.id);
      card.classList.toggle("kin-a", id === k.a);
      card.classList.toggle("kin-b", id === k.b);
      card.classList.toggle("kin-on", on.has(id) || id === k.a || id === k.b);
    }
    // линия цепочки: родитель → ребёнок по «шине», супруги — по горизонтали
    for (let i = 1; i < k.path.length; i++) {
      const p = state.placed.get(k.path[i - 1]), q = state.placed.get(k.path[i]);
      if (!p || !q) continue;
      let d;
      if (Math.abs(p.y - q.y) < 1) {
        const [l, r] = p.x < q.x ? [p, q] : [q, p];
        d = `M${l.x + W} ${l.y + H / 2}H${r.x}`;
      } else {
        const [u, w] = p.y < q.y ? [p, q] : [q, p];
        const mid = w.y - VG / 2;
        d = `M${u.x + W / 2} ${u.y + H}V${mid}H${w.x + W / 2}V${w.y}`;
      }
      kinG.append(el("path", { d, class: "kin-line" }));
    }
  }
  function kinPanel() {
    if (!panel) return;
    const k = state.kin, P = (id) => state.people.get(id);
    const name = (id) => `<b>${esc([P(id).name, P(id).surname].filter(Boolean).join(" ") || P(id).full)}</b>`;
    let body;
    if (!k.a) body = `<p>Нажмите на первого человека.</p>`;
    else if (!k.b) body = `<p>${name(k.a)}</p><p class="muted small">Теперь нажмите на второго.</p>`;
    else if (!k.lines) body = `<p class="muted">Считаем…</p>`;
    else if (!k.lines.length) body = `<p>${name(k.a)}</p><p>${name(k.b)}</p><p class="muted">${k.error ? "Не удалось посчитать — проверьте связь." : "Родства между ними в древе не найдено."}</p>`;
    else {
      const l = k.lines[0];
      const also = (xs) => (xs && xs.length ? `<div class="small muted">иначе: ${esc(xs.join(", "))}</div>` : "");
      const hidden = k.path.filter((id) => !state.placed.has(id)).length;
      body = `<p class="small muted">Кем приходятся друг другу:</p>
        <p>${name(k.b)} — <span class="kin-term">${esc(l.term)}</span></p>${also(l.aliases)}
        <p>${name(k.a)} — <span class="kin-term">${esc(l.back)}</span></p>${also(l.back_aliases)}
        ${l.age_note ? `<p class="small">${esc(l.age_note)}</p>` : ""}
        ${hidden ? `<p class="small muted">Часть цепочки не помещается в одно древо — она есть на странице «Подробнее».</p>` : ""}
        ${k.lines.length > 1 ? `<p class="small muted">Есть и другие линии родства — на странице «Подробнее».</p>` : ""}`;
    }
    panel.innerHTML = `<div class="card kin-panel"><button class="close" title="Выйти из режима «Родство»">×</button>
      <div class="kin-panel-h">Родство</div>${body}
      <div class="row" style="gap:.3rem;margin-top:.4rem">
        ${k.b && k.url ? `<a class="btn small primary" href="${esc(k.url)}">Подробнее</a>` : ""}
        ${k.a && k.b ? `<button type="button" class="btn small" data-kin="swap" title="Поменять местами">⇄</button>` : ""}
        ${k.a ? `<button type="button" class="btn small" data-kin="reset">Выбрать заново</button>` : ""}
      </div>
      ${k.a && k.b ? `<div class="small muted" style="margin-top:.4rem">Нажмите на другого человека — сравним с первым.</div>` : ""}</div>`;
    panel.hidden = false;
    panel.querySelector(".close").onclick = kinStop;
    panel.querySelectorAll("[data-kin]").forEach((b) => (b.onclick = () => {
      if (b.dataset.kin === "swap") { const { a, b: bb } = k; k.a = bb; kinPick(a); }
      else { Object.assign(k, { a: null, b: null, lines: null, path: [] }); render(false); }
    }));
  }
  if (kinBtn) kinBtn.addEventListener("click", () => (state.kin ? kinStop() : kinStart()));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && state.kin && document.activeElement !== search) kinStop(); });

  // ---------- поиск ----------
  const search = document.getElementById("tree-search");
  const results = search.nextElementSibling;
  let found = [], cursor = 0;
  search.addEventListener("input", () => {
    const words = search.value.toLowerCase().replace(/ё/g, "е").split(/\s+/).filter(Boolean);
    if (!words.length) { results.hidden = true; return; }
    found = [...state.people.values()].filter((p) => {
      const hay = (p.full + " " + (p.ofull || "") + " " + p.years).toLowerCase().replace(/ё/g, "е");
      return words.every((w) => hay.includes(w));
    }).slice(0, 12);
    cursor = 0;
    results.innerHTML = found.map((p, i) => `<div data-i="${i}" class="${i === 0 ? "on" : ""}">${esc(p.full)}${p.ofull ? ` <span class="small">/ ${esc(p.ofull)}</span>` : ""} <span class="muted small">${esc(p.years)}</span></div>`).join("") || `<div class="muted">Не найдено</div>`;
    results.hidden = false;
  });
  const pick = (i) => {
    if (!found[i]) return;
    state.focus = found[i].id;
    results.hidden = true;
    search.value = "";
    render(false);
  };
  results.addEventListener("mousedown", (e) => { const d = e.target.closest("[data-i]"); if (d) pick(+d.dataset.i); });
  search.addEventListener("keydown", (e) => {
    if (results.hidden) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      cursor = (cursor + (e.key === "ArrowDown" ? 1 : found.length - 1)) % Math.max(found.length, 1);
      results.querySelectorAll("[data-i]").forEach((d, i) => d.classList.toggle("on", i === cursor));
    } else if (e.key === "Enter") { e.preventDefault(); pick(cursor); }
    else if (e.key === "Escape") results.hidden = true;
  });
  search.addEventListener("blur", () => setTimeout(() => (results.hidden = true), 150));
  window.addEventListener("resize", () => centerOn(state.focus, false));
})();

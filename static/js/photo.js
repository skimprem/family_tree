// Фото: отметки людей (кружки по наведению), для редакторов — добавление, перенос, портрет, удаление.
(() => {
  const stage = document.getElementById("stage");
  if (!stage) return;
  const tags = JSON.parse(stage.dataset.tags || "[]");
  const editable = !!stage.dataset.editable;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let placing = null; // {id, name}

  function drawDots() {
    stage.querySelectorAll(".tag-dot").forEach((d) => d.remove());
    for (const t of tags) {
      if (t.x == null) continue;
      const a = document.createElement("a");
      a.className = "tag-dot";
      a.href = t.url;
      a.style.left = t.x + "%";
      a.style.top = t.y + "%";
      a.dataset.id = t.id;
      a.innerHTML = `<span>${esc(t.name)}</span>`;
      stage.append(a);
    }
  }
  drawDots();

  // подсветка кружка при наведении на имя в списке
  document.getElementById("tag-list")?.addEventListener("mouseover", (e) => {
    const chip = e.target.closest("a.chip");
    stage.querySelectorAll(".tag-dot").forEach((d) => d.classList.toggle("hl", !!chip && chip.getAttribute("href") === d.getAttribute("href")));
  });
  document.getElementById("tag-list")?.addEventListener("mouseleave", () => stage.querySelectorAll(".tag-dot").forEach((d) => d.classList.remove("hl")));

  // листание стрелками
  document.addEventListener("keydown", (e) => {
    if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
    if (e.key === "ArrowLeft") document.getElementById("prev-photo")?.click();
    if (e.key === "ArrowRight") document.getElementById("next-photo")?.click();
  });

  if (!editable) return;

  async function api(body) {
    const r = await fetch(stage.dataset.api, {
      method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": window.csrfToken() },
      body: JSON.stringify(body),
    });
    if (!r.ok) { alert("Не удалось сохранить отметку"); return; }
    location.reload();
  }

  const editor = document.getElementById("tag-editor");
  const hint = document.getElementById("tag-hint");
  const list = document.createElement("div");
  list.className = "small";
  list.style.marginTop = ".5rem";
  list.innerHTML = tags.map((t) => `<div class="row" style="gap:.4rem;padding:.2rem 0" data-id="${t.id}">
      <span style="flex:1">${esc(t.name)}${t.x == null ? ' <span class="muted">(без места)</span>' : ""}${t.avatar ? ' <span class="pill">портрет</span>' : ""}</span>
      <button class="btn-link" data-act="move" type="button">${t.x == null ? "указать" : "перенести"}</button>
      ${t.avatar ? "" : '<button class="btn-link" data-act="avatar" type="button" title="Использовать как портрет в древе">портрет</button>'}
      <button class="btn-link" data-act="remove" type="button">убрать</button></div>`).join("");
  editor.append(list);
  list.addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const id = Number(b.closest("[data-id]").dataset.id);
    const t = tags.find((x) => x.id === id);
    if (b.dataset.act === "move") startPlacing(t.id, t.name);
    else if (b.dataset.act === "remove") { if (confirm(`Убрать отметку «${t.name}»?`)) api({ action: "remove", person: id }); }
    else api({ action: "avatar", person: id });
  });

  function startPlacing(id, name) {
    placing = { id, name };
    stage.classList.add("tagging");
    hint.innerHTML = `Щёлкните по лицу: <b>${esc(name)}</b>. <button type="button" class="btn small" id="no-place">Без места</button> <button type="button" class="btn small" id="cancel-place">Отмена</button>`;
    document.getElementById("no-place").onclick = () => api({ action: "add", person: id });
    document.getElementById("cancel-place").onclick = () => location.reload();
    stage.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  stage.addEventListener("click", (e) => {
    if (!placing) return;
    e.preventDefault();
    const img = document.getElementById("photo-img").getBoundingClientRect();
    const x = ((e.clientX - img.left) / img.width) * 100, y = ((e.clientY - img.top) / img.height) * 100;
    api({ action: tags.some((t) => t.id === placing.id) ? "move" : "add", person: placing.id, x, y });
  });

  // поиск человека для отметки (по серверу, чтобы не грузить всё древо)
  const input = document.getElementById("tag-search");
  const results = input.nextElementSibling;
  let timer = null;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (!q) { results.hidden = true; return; }
    timer = setTimeout(async () => {
      const r = await fetch(stage.dataset.search + "?q=" + encodeURIComponent(q), { headers: { Accept: "application/json" } });
      const data = await r.json();
      results.innerHTML = data.results.map((p, i) => `<div data-key="${esc(p.key)}" data-i="${i}">${esc(p.name)} <span class="muted small">${esc(p.years)}</span></div>`).join("") || '<div class="muted">Не найдено</div>';
      results.hidden = false;
      results._data = data.results;
    }, 200);
  });
  results.addEventListener("mousedown", (e) => {
    const d = e.target.closest("[data-i]");
    if (!d) return;
    const p = results._data[+d.dataset.i];
    results.hidden = true;
    input.value = "";
    startPlacing(p.id, p.name);
  });
  input.addEventListener("blur", () => setTimeout(() => (results.hidden = true), 150));
})();

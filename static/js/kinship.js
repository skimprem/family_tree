/* Страница «Родство»: выбор двух человек поиском по серверу; когда выбраны оба — сразу показать. */
(function () {
  "use strict";
  const form = document.querySelector(".kin-form");
  if (!form) return;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  form.querySelectorAll(".kin-pick").forEach((box) => {
    const input = box.querySelector("input[type=search]");
    const results = box.querySelector(".search-results");
    const hidden = box.querySelector("input[type=hidden]");
    let timer = null, list = [], active = -1;
    function show() {
      results.innerHTML = list.map((p, i) => `<div data-i="${i}" class="${i === active ? "on" : ""}">${esc(p.name)} <span class="muted small">${esc(p.years)}</span></div>`).join("") || '<div class="muted">Не найдено</div>';
      results.hidden = false;
    }
    function choose(p) {
      hidden.value = p.key;
      input.value = p.name;
      results.hidden = true;
      if ([...form.querySelectorAll("input[type=hidden]")].every((h) => h.value)) form.submit();
    }
    input.addEventListener("input", () => {
      hidden.value = "";
      clearTimeout(timer);
      const q = input.value.trim();
      if (!q) { results.hidden = true; return; }
      timer = setTimeout(async () => {
        const r = await fetch(form.dataset.search + "?q=" + encodeURIComponent(q), { headers: { Accept: "application/json" } });
        list = (await r.json()).results;
        active = list.length ? 0 : -1;
        show();
      }, 200);
    });
    input.addEventListener("keydown", (e) => {
      if (results.hidden || !list.length) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        active = (active + (e.key === "ArrowDown" ? 1 : list.length - 1)) % list.length;
        show();
      } else if (e.key === "Enter") {
        e.preventDefault();
        choose(list[active]);
      }
    });
    results.addEventListener("mousedown", (e) => {
      const d = e.target.closest("[data-i]");
      if (d) choose(list[+d.dataset.i]);
    });
    input.addEventListener("focus", () => input.select());
    input.addEventListener("blur", () => setTimeout(() => (results.hidden = true), 150));
  });
})();

// Форма человека: поля о смерти активны, только если отмечено «Умер(ла)»
(() => {
  const box = document.getElementById("id_is_deceased");
  if (!box) return;
  const blocks = document.querySelectorAll("[data-death]");
  const sync = () => blocks.forEach((p) => {
    p.classList.toggle("off", !box.checked);
    p.querySelectorAll("input, select, textarea").forEach((i) => { i.disabled = !box.checked; });
  });
  box.addEventListener("change", () => {
    sync();
    if (box.checked) blocks[0]?.querySelector("input")?.focus();
  });
  sync();
})();

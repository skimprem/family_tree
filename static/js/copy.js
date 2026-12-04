// Нажатие на <code class="type-in"> копирует текст — чтобы вставить в поиск архива
document.addEventListener("click", (e) => {
  const el = e.target.closest(".type-in");
  if (!el || !navigator.clipboard) return;
  navigator.clipboard.writeText(el.textContent.trim()).then(() => {
    el.classList.add("copied");
    setTimeout(() => el.classList.remove("copied"), 1200);
  });
});

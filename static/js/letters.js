// Кнопки букв для оригинального написания: появляются под выбором языка и вставляют букву
// в поле, где стоит курсор (раскладку переключать не нужно).
(() => {
  const LETTERS = {
    uk: "і ї є ґ І Ї Є Ґ ʼ", be: "і ў І Ў ʼ", pl: "ą ć ę ł ń ó ś ź ż Ą Ć Ę Ł Ń Ó Ś Ź Ż",
    de: "ä ö ü ß Ä Ö Ü", lt: "ą č ę ė į š ų ū ž Č Š Ž", lv: "ā č ē ģ ī ķ ļ ņ š ū ž",
    et: "ä ö õ ü š ž", ro: "ă â î ș ț Ă Â Î Ș Ț", cs: "á č ď é ě í ň ó ř š ť ú ů ý ž Č Ř Š Ž",
    sk: "á ä č ď é í ĺ ľ ň ó ô ŕ š ť ú ý ž", hu: "á é í ó ö ő ú ü ű", fi: "ä ö å", fr: "à â ç é è ê ë î ï ô ù û ü œ",
    tt: "ә ө ү җ ң һ Ә Ө Ү Җ Ң Һ", kk: "ә ғ қ ң ө ұ ү һ і Ә Ғ Қ Ң Ө Ұ Ү І",
  };
  let last = null;
  document.addEventListener("focusin", (e) => {
    if (e.target.matches("input[type=text], textarea")) last = e.target;
  });
  for (const box of document.querySelectorAll("[data-letters-for]")) {
    const select = document.getElementById(box.dataset.lettersFor);
    const scope = box.closest("[data-letters-scope]") || document;
    const draw = () => {
      const set = LETTERS[select.value];
      box.hidden = !set;
      box.innerHTML = set ? '<span class="muted small">Вставить: </span>' + set.split(" ").map(
        (ch) => `<button type="button" class="btn small letter">${ch}</button>`).join("") : "";
    };
    select.addEventListener("change", draw);
    draw();
    // mousedown + preventDefault: фокус остаётся в поле ввода
    box.addEventListener("mousedown", (e) => {
      const b = e.target.closest("button.letter");
      if (!b) return;
      e.preventDefault();
      const input = last && scope.contains(last) ? last : scope.querySelector("input[type=text]");
      if (!input) return;
      const [a, z] = [input.selectionStart ?? input.value.length, input.selectionEnd ?? input.value.length];
      input.value = input.value.slice(0, a) + b.textContent + input.value.slice(z);
      input.setSelectionRange(a + 1, a + 1);
      input.focus();
    });
  }
})();

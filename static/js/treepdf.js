/* Выгрузка открытого древа в PDF — то, что открыто на экране (вид, число поколений, «в оригинале»), целиком.
   PDF векторный: текст ищется и выделяется, шрифты PT Serif / PT Sans с кириллицей вшиваются, фото — по желанию.
   Всё делает браузер; jsPDF, svg2pdf.js и шрифты загружаются только при нажатии «Скачать». */
(function () {
  "use strict";
  const box = document.getElementById("pdf-export");
  if (!box) return;
  const cfg = box.dataset;
  const go = box.querySelector("[data-pdf-go]");
  const status = box.querySelector(".pdf-status");
  const NS = "http://www.w3.org/2000/svg";
  const VIEWS = { hourglass: "Песочные часы", descendants: "Потомки", fan: "Веер предков" };
  const PAGES = { a4: [595.28, 841.89], a3: [841.89, 1190.55] };   // пункты, книжная
  const MAX_PT = 14400;          // предел размера страницы PDF (200 дюймов)
  const PX_TO_PT = 0.75;

  // ---------------------------------------------------------------- загрузка по требованию
  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.onload = resolve;
      s.onerror = () => reject(new Error("не загрузилась библиотека"));
      document.head.append(s);
    });
  }
  let libs = null;
  const loadLibs = () => (libs = libs || loadScript(cfg.jspdf).then(() => loadScript(cfg.svg2pdf)));

  const bytes = {};
  function fontBytes(url) {
    bytes[url] = bytes[url] || fetch(url).then((r) => {
      if (!r.ok) throw new Error("не загрузился шрифт");
      return r.arrayBuffer();
    });
    return bytes[url];
  }
  const faces = {};
  async function prepareFonts(serif) {
    const fam = serif ? "PTSerif" : "PTSans";
    const [regular, bold] = await Promise.all(
      (serif ? [cfg.serifRegular, cfg.serifBold] : [cfg.sansRegular, cfg.sansBold]).map(fontBytes));
    if (!faces[fam]) {   // тот же шрифт — в странице, чтобы измерять подписи им же
      faces[fam] = Promise.all([[regular, "400"], [bold, "700"]].map(async ([buf, weight]) => {
        const face = new FontFace(fam, buf.slice(0), { weight });
        await face.load();
        document.fonts.add(face);
      }));
    }
    await faces[fam];
    return { fam, regular, bold };
  }
  function base64(buf) {
    const a = new Uint8Array(buf);
    let s = "";
    for (let i = 0; i < a.length; i += 0x8000) s += String.fromCharCode.apply(null, a.subarray(i, i + 0x8000));
    return btoa(s);
  }

  // ---------------------------------------------------------------- цвета и стили → атрибуты
  // svg2pdf не знает CSS-переменных и color-mix(): переводим любой цвет в rgb через canvas
  const cv = document.createElement("canvas");
  cv.width = cv.height = 1;
  const cx = cv.getContext("2d", { willReadFrequently: true });
  const colorCache = new Map();
  function rgb(value) {
    if (!value || value === "none") return ["none", 1];
    if (!colorCache.has(value)) {
      cx.clearRect(0, 0, 1, 1);
      cx.fillStyle = "#000";
      cx.fillStyle = value;
      cx.fillRect(0, 0, 1, 1);
      const d = cx.getImageData(0, 0, 1, 1).data;
      colorCache.set(value, d[3] === 0 ? ["none", 1] : [`rgb(${d[0]},${d[1]},${d[2]})`, +(d[3] / 255).toFixed(3)]);
    }
    return colorCache.get(value);
  }
  function inlineStyles(root, fam) {
    root.querySelectorAll("rect,circle,ellipse,path,line,polyline,polygon,text").forEach((n) => {
      const cs = getComputedStyle(n);
      const [fill, fillOp] = rgb(cs.fill);
      const [stroke, strokeOp] = rgb(cs.stroke);
      n.setAttribute("fill", fill);
      if (fillOp < 1) n.setAttribute("fill-opacity", fillOp);
      n.setAttribute("stroke", stroke);
      if (stroke !== "none") {
        if (strokeOp < 1) n.setAttribute("stroke-opacity", strokeOp);
        n.setAttribute("stroke-width", parseFloat(cs.strokeWidth) || 1);
        if (cs.strokeDasharray && cs.strokeDasharray !== "none") {
          n.setAttribute("stroke-dasharray", cs.strokeDasharray.replace(/px/g, ""));
        }
      }
      if (cs.opacity !== "1") n.setAttribute("opacity", cs.opacity);
      if (n.tagName === "text") {
        n.setAttribute("font-family", fam);
        n.setAttribute("font-size", parseFloat(cs.fontSize));
        n.setAttribute("font-weight", +cs.fontWeight >= 600 ? "bold" : "normal");
      }
      n.removeAttribute("style");
      n.removeAttribute("class");
    });
  }

  // ---------------------------------------------------------------- фото
  function toDataUrl(blob) {
    return new Promise((resolve) => {
      const fr = new FileReader();
      fr.onload = () => resolve(fr.result);
      fr.readAsDataURL(blob);
    });
  }
  async function embedImages(root, withPhotos) {
    const images = [...root.querySelectorAll("image")];
    await Promise.all(images.map(async (im) => {
      if (withPhotos) {
        try {
          const r = await fetch(im.getAttribute("href"), { credentials: "same-origin" });
          if (r.ok) {
            im.setAttribute("href", await toDataUrl(await r.blob()));
            return;
          }
        } catch (e) { /* без фото — инициал, как у людей без портрета */ }
      }
      const card = im.closest("g");
      const name = card && card.querySelector("text[data-text]");
      const letter = ((name && name.dataset.text) || "?").charAt(0).toUpperCase();
      const t = document.createElementNS(NS, "text");
      t.setAttribute("class", "initial");
      t.setAttribute("x", +im.getAttribute("x") + 24);
      t.setAttribute("y", +im.getAttribute("y") + 31);
      t.setAttribute("text-anchor", "middle");
      t.textContent = letter;
      im.replaceWith(t);
    }));
  }

  // ---------------------------------------------------------------- сборка
  function svgEl(tag, attrs, text) {
    const n = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v));
    if (text !== undefined) n.textContent = text;
    return n;
  }

  async function build(format, withPhotos) {
    const T = window.FamilyTree;
    const cur = T && T.current();
    if (!cur || !cur.person) throw new Error("древо ещё не загрузилось");
    const root = document.documentElement;
    const screenTheme = root.dataset.theme || "parchment";
    const theme = screenTheme === "dark" ? "light" : screenTheme;   // тёмный фон для печати не годится
    const serif = /PT Serif|Georgia|Times/.test(getComputedStyle(root).getPropertyValue("--font"));
    const fonts = await prepareFonts(serif);

    // копия древа вне экрана, со светлой темой — чтобы браузер посчитал стили и размеры
    const host = document.createElement("div");
    host.dataset.theme = theme;
    host.style.cssText = "position:fixed;left:-100000px;top:0;width:10px;height:10px;overflow:hidden";
    document.body.append(host);
    try {
      const svg = svgEl("svg", { xmlns: NS });
      const defs = T.svg.querySelector("defs");
      if (defs) svg.append(defs.cloneNode(true));
      const content = T.viewport.cloneNode(true);
      content.removeAttribute("style");
      content.querySelectorAll(".more, title").forEach((n) => n.remove());
      svg.append(content);
      host.append(svg);
      content.querySelectorAll("text").forEach((t) => { t.style.fontFamily = fonts.fam; });
      // подписи заново подгоняем под ширину карточки: в PDF нет подсказок при наведении, поэтому
      // сначала уменьшаем шрифт (до 70%), и только если не помещается — обрезаем
      const max = T.cardWidth - 78;
      content.querySelectorAll("text.fit").forEach((t) => {
        let s = t.dataset.text ?? t.textContent;
        t.textContent = s;
        const base = parseFloat(getComputedStyle(t).fontSize);
        let size = base;
        while (size > base * 0.7 && t.getComputedTextLength() > max) {
          size -= 0.5;
          t.style.fontSize = size + "px";
        }
        while (s.length > 2 && t.getComputedTextLength() > max) {
          s = s.slice(0, -1);
          t.textContent = s + "…";
        }
      });
      await embedImages(content, withPhotos);
      content.querySelectorAll("text.initial").forEach((t) => { t.style.fontFamily = fonts.fam; });

      const b = content.getBBox();
      const css = getComputedStyle(host);
      const color = (name) => rgb(css.getPropertyValue(name).trim())[0];
      const M = 32, HEAD = 62, FOOT = 28;
      const width = Math.ceil(Math.max(b.width + 2 * M, 520));
      const height = Math.ceil(b.height + 2 * M + HEAD + FOOT);
      content.setAttribute("transform", `translate(${(width - b.width) / 2 - b.x},${M + HEAD - b.y})`);
      svg.setAttribute("width", width);
      svg.setAttribute("height", height);
      svg.setAttribute("viewBox", `0 0 ${width} ${height}`);

      const date = new Date().toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });
      const who = cur.orig && cur.person.ofull ? cur.person.ofull : cur.person.full;
      const head = [
        svgEl("rect", { x: 0, y: 0, width, height, fill: color("--surface") }),
        svgEl("text", { x: M, y: 38, "font-size": 20, "font-weight": "bold", fill: color("--text") }, cfg.family),
        svgEl("text", { x: M, y: 58, "font-size": 12, fill: color("--muted") },
          `${VIEWS[cur.view] || ""}: ${who}${cur.person.years ? " (" + cur.person.years + ")" : ""}`),
        svgEl("line", { x1: M, y1: 70, x2: width - M, y2: 70, stroke: color("--border"), "stroke-width": 1 }),
        svgEl("text", { x: M, y: height - 12, "font-size": 9.5, fill: color("--muted") },
          `Семейное древо · ${location.host} · ${date}`),
      ];
      svg.insertBefore(head[0], content);
      head.slice(1).forEach((n) => { n.style.fontFamily = fonts.fam; svg.append(n); });
      inlineStyles(svg, fonts.fam);

      // страница: под размер древа или A4/A3 с подходящей ориентацией
      const ptW = width * PX_TO_PT, ptH = height * PX_TO_PT;
      let pageW, pageH, scale, x = 0, y = 0;
      if (format === "fit") {
        scale = Math.min(1, MAX_PT / Math.max(ptW, ptH));
        pageW = ptW * scale;
        pageH = ptH * scale;
      } else {
        [pageW, pageH] = PAGES[format];
        if (ptW > ptH) [pageW, pageH] = [pageH, pageW];
        const margin = 18;
        scale = Math.min((pageW - 2 * margin) / ptW, (pageH - 2 * margin) / ptH);
        x = (pageW - ptW * scale) / 2;
        y = (pageH - ptH * scale) / 2;
      }
      const { jsPDF } = window.jspdf;
      const doc = new jsPDF({ unit: "pt", format: [pageW, pageH], orientation: pageW > pageH ? "l" : "p",
        compress: true });
      doc.addFileToVFS(`${fonts.fam}-Regular.ttf`, base64(fonts.regular));
      doc.addFont(`${fonts.fam}-Regular.ttf`, fonts.fam, "normal");
      doc.addFileToVFS(`${fonts.fam}-Bold.ttf`, base64(fonts.bold));
      doc.addFont(`${fonts.fam}-Bold.ttf`, fonts.fam, "bold");
      doc.setProperties({ title: `${cfg.family} — ${cur.person.full}`, subject: VIEWS[cur.view] || "",
        creator: "Семейное древо" });
      await window.svg2pdf.svg2pdf(svg, doc, { x, y, width: ptW * scale, height: ptH * scale });
      const name = `${cfg.slug}-${cur.person.key}-${cur.view}${format === "fit" ? "" : "-" + format}.pdf`;
      doc.save(name);
      return { name, scale };
    } finally {
      host.remove();
    }
  }

  go.addEventListener("click", async () => {
    const format = box.querySelector("[name=pdf-format]:checked").value;
    const photos = box.querySelector("[name=pdf-photos]").checked;
    go.disabled = true;
    status.textContent = "Готовлю PDF…";
    try {
      await loadLibs();
      const res = await build(format, photos);
      status.textContent = `Готово: ${res.name}` +
        (format !== "fit" && res.scale < 0.45 ? ". Древо крупное — для печати лучше A3 или меньше поколений" : "");
    } catch (err) {
      console.error(err);
      status.textContent = "Не получилось: " + (err && err.message ? err.message : err);
    } finally {
      go.disabled = false;
    }
  });
})();

/* Home Budget – wykresy (Chart.js) i drobne zachowania formularzy. */
(function () {
  "use strict";

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const palette = () => ["--c1", "--c2", "--c3", "--c4", "--c5", "--c6", "--c7"].map(css);
  const alpha = (color, a) => {
    const m = color.match(/^#([0-9a-f]{6})$/i);
    if (!m) return color;
    const n = parseInt(m[1], 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
  };
  const money = new Intl.NumberFormat("pl-PL", { style: "currency", currency: "PLN", maximumFractionDigits: 0 });
  const moneyFull = new Intl.NumberFormat("pl-PL", { style: "currency", currency: "PLN", minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const num = new Intl.NumberFormat("pl-PL", { maximumFractionDigits: 2 });
  const readJSON = (id) => {
    const el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
  };

  function baseOptions(unit) {
    const fmt = unit === "PLN" ? (v) => money.format(v) : (v) => `${num.format(v)} ${unit || ""}`;
    const fmtFull = unit === "PLN" ? (v) => moneyFull.format(v) : (v) => `${num.format(v)} ${unit || ""}`;
    return {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      animation: { duration: 250 },
      scales: {
        x: {
          type: "time",
          time: { tooltipFormat: "dd.MM.yyyy", displayFormats: { day: "dd.MM", week: "dd.MM", month: "MM.yyyy", quarter: "MM.yyyy", year: "yyyy" } },
          grid: { display: false },
          ticks: { color: css("--muted"), maxRotation: 0, autoSkipPadding: 18 },
          border: { color: css("--border") },
        },
        y: {
          ticks: { color: css("--muted"), callback: fmt },
          grid: { color: css("--border") },
          border: { display: false },
        },
      },
      plugins: {
        legend: { labels: { color: css("--text"), boxWidth: 12, boxHeight: 12, usePointStyle: true, filter: (item) => !item.text.startsWith("_") } },
        tooltip: {
          filter: (item) => !item.dataset.label.startsWith("_"),
          callbacks: { label: (ctx) => `${ctx.dataset.label}: ${ctx.parsed.y == null ? "—" : fmtFull(ctx.parsed.y)}` },
        },
      },
    };
  }

  /* spec: { unit, series: [{label, points:[{x,y}], color, dashed, fill, area, hidden, stepped, band:[lo,hi]}] } */
  function lineChart(canvas, spec) {
    const colors = palette();
    const datasets = [];
    spec.series.forEach((s, i) => {
      const color = s.color ? css(s.color) || s.color : colors[i % colors.length];
      if (s.band) {
        datasets.push({ label: "_lo", data: s.band[0], borderWidth: 0, pointRadius: 0, fill: false, spanGaps: true });
        datasets.push({ label: "_hi", data: s.band[1], borderWidth: 0, pointRadius: 0, fill: "-1", backgroundColor: alpha(color, 0.13), spanGaps: true });
      }
      datasets.push({
        label: s.label,
        data: s.points,
        borderColor: color,
        backgroundColor: s.area ? alpha(color, 0.12) : color,
        fill: s.area ? "origin" : false,
        borderWidth: s.width || 2,
        borderDash: s.dashed ? [6, 4] : undefined,
        pointRadius: s.pointRadius ?? (s.points.length > 40 ? 0 : 2.5),
        pointHoverRadius: 4,
        tension: 0,
        stepped: s.stepped ? "before" : false,
        hidden: !!s.hidden,
        spanGaps: true,
      });
    });
    return new Chart(canvas, { type: "line", data: { datasets }, options: baseOptions(spec.unit || "PLN") });
  }

  function doughnut(canvas, spec) {
    const colors = palette();
    return new Chart(canvas, {
      type: "doughnut",
      data: { labels: spec.labels, datasets: [{ data: spec.values, backgroundColor: spec.labels.map((_, i) => colors[i % colors.length]), borderColor: css("--surface"), borderWidth: 2 }] },
      options: {
        responsive: true, maintainAspectRatio: false, cutout: "62%",
        plugins: {
          legend: { position: "right", labels: { color: css("--text"), boxWidth: 12, usePointStyle: true } },
          tooltip: {
            callbacks: {
              label: (ctx) => {
                const total = ctx.dataset.data.reduce((a, b) => a + b, 0);
                return `${ctx.label}: ${money.format(ctx.parsed)} (${num.format((ctx.parsed / total) * 100)}%)`;
              },
            },
          },
        },
      },
    });
  }

  function barChart(canvas, spec) {
    const opts = baseOptions("PLN");
    opts.scales.x = { type: "category", grid: { display: false }, ticks: { color: css("--muted") } };
    return new Chart(canvas, {
      data: {
        labels: spec.labels,
        datasets: [
          ...spec.bars.map((b) => ({ type: "bar", label: b.label, data: b.data, backgroundColor: alpha(css(b.color), 0.8), borderRadius: 4, maxBarThickness: 28 })),
          ...(spec.lines || []).map((l) => ({ type: "line", label: l.label, data: l.data, borderColor: css(l.color), borderDash: [6, 4], borderWidth: 2, pointRadius: 0, fill: false })),
        ],
      },
      options: opts,
    });
  }

  window.HB = { lineChart, doughnut, barChart, readJSON, money, moneyFull };

  /* Pola formularza zależne od rodzaju instrumentu: data-show-when="liability metal has_rate …" */
  function bindKindFields() {
    const select = document.querySelector("[data-kind-select]");
    const meta = readJSON("kind-meta");
    if (!select || !meta) return;
    const update = () => {
      const k = meta[select.value] || {};
      document.querySelectorAll("[data-show-when]").forEach((el) => {
        const conds = el.dataset.showWhen.split(" ");
        const show = conds.some((c) => (c.startsWith("!") ? !k[c.slice(1)] : !!k[c]));
        el.hidden = !show;
        el.querySelectorAll("input, select, textarea").forEach((i) => (i.disabled = !show));
      });
      const hint = document.querySelector("[data-kind-hint]");
      if (hint) hint.textContent = k.hint || "";
    };
    select.addEventListener("change", update);
    update();
  }

  /* Etykieta i podpowiedź pola kwoty zależna od typu operacji */
  function bindEntryForm() {
    const form = document.querySelector("[data-entry-form]");
    if (!form) return;
    const type = form.querySelector("select[name=type]");
    const hints = readJSON("entry-hints") || {};
    const hintEl = form.querySelector("[data-entry-hint]");
    const update = () => { if (hintEl) hintEl.textContent = hints[type.value] || ""; };
    type.addEventListener("change", update);
    update();
  }

  document.addEventListener("submit", (ev) => {
    const msg = ev.target.dataset.confirm;
    if (msg && !window.confirm(msg)) ev.preventDefault();
  });

  /* Filtr instrumentów w podsumowaniu */
  function bindFilter() {
    const form = document.getElementById("filter-form");
    if (!form) return;
    const boxes = () => form.querySelectorAll("input[name=i]");
    const sync = () => form.querySelectorAll("fieldset").forEach((fs) => {
      const items = [...fs.querySelectorAll("input[name=i]")];
      const t = fs.querySelector("[data-group-toggle]");
      const n = items.filter((b) => b.checked).length;
      t.checked = n === items.length;
      t.indeterminate = n > 0 && n < items.length;
    });
    form.querySelectorAll("[data-check-all]").forEach((btn) => btn.addEventListener("click", () => {
      boxes().forEach((b) => (b.checked = btn.dataset.checkAll === "1"));
      sync();
    }));
    form.querySelectorAll("[data-group-toggle]").forEach((t) => t.addEventListener("change", () => {
      t.closest("fieldset").querySelectorAll("input[name=i]").forEach((b) => (b.checked = t.checked));
    }));
    boxes().forEach((b) => b.addEventListener("change", sync));
    // token CSRF wysyłamy tylko przy zapisie (POST), nie trafia do adresu URL przy zwykłym filtrowaniu
    const csrf = form.querySelector("[data-csrf]");
    form.querySelector("[data-save-default]").addEventListener("click", () => (csrf.disabled = false));
    form.addEventListener("submit", (ev) => { if (ev.submitter && !ev.submitter.hasAttribute("data-save-default")) csrf.disabled = true; });
    sync();
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindFilter();
    bindKindFields();
    bindEntryForm();
  });
})();

// Menu wysuwane (hamburger) na telefonie
(function () {
  function init() {
    const btn = document.querySelector('.nav-toggle');
    const menu = document.getElementById('site-menu');
    if (!btn || !menu) return;
    const set = (open) => {
      menu.classList.toggle('open', open);
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    };
    btn.addEventListener('click', (e) => { e.stopPropagation(); set(!menu.classList.contains('open')); });
    document.addEventListener('click', (e) => {
      if (menu.classList.contains('open') && !menu.contains(e.target)) set(false);
    });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') set(false); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();

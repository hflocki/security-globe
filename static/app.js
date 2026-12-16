/* Security Globe – world page.
   Layout, flat map and globe follow the world page of UniFi Sonar (MIT, github.com/lexi1986/unifi-sonar). */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nf = (v) => (v == null || isNaN(v) ? "–" : Number(v).toLocaleString("de-DE"));
  const hhmm = (ts) => new Date(ts * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  const store = {
    get(k, d) { try { const v = localStorage.getItem("sg." + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem("sg." + k, JSON.stringify(v)); } catch (e) { /* no storage */ } },
  };
  const ICONS = {
    globe: '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
    "arrow-up-right": '<path d="M7 7h10v10"/><path d="M7 17 17 7"/>',
    "arrow-down-left": '<path d="M17 7 7 17"/><path d="M17 17H7V7"/>',
    octagon: '<path d="M12 16h.01"/><path d="M12 8v4"/><path d="M15.31 2a2 2 0 0 1 1.42.59l4.68 4.68A2 2 0 0 1 22 8.69v6.62a2 2 0 0 1-.59 1.42l-4.68 4.68a2 2 0 0 1-1.42.59H8.69a2 2 0 0 1-1.42-.59l-4.68-4.68A2 2 0 0 1 2 15.31V8.69a2 2 0 0 1 .59-1.42l4.68-4.68A2 2 0 0 1 8.69 2z"/>',
    shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
  };
  const icon = (n) => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ""}</svg>`;
  const meter = (pct) => `<div class="meter"><span style="width:${Math.min(100, Math.max(0, pct || 0))}%"></span></div>`;
  const C = { cyan: "#39D8F4", violet: "#9C84FF", rose: "#FB7185" };
  const DIR = { out: ["Anfragen", C.cyan], blocked: ["Blockiert (UniFi)", C.rose] };
  const ccName = (() => {
    let dn = null;
    try { dn = new Intl.DisplayNames(["de"], { type: "region" }); } catch (e) { /* old browser */ }
    return (cc) => { try { return (cc && dn?.of(cc)) || cc || "Unbekannt"; } catch (e) { return cc; } };
  })();

  const world = { hours: store.get("hours", 6), client: "", show: store.get("show", { out: true, blocked: true }),
                  mode: store.get("mode", "flat"), globe: null, data: null, byCc: {}, focus: null, view: null };

  function arcPath(a, b, kind) {
    const [x1, y1] = a, [x2, y2] = b, d = Math.hypot(x2 - x1, y2 - y1);
    const lift = d * (kind === "blocked" ? 0.36 : 0.28), mx = (x1 + x2) / 2, my = (y1 + y2) / 2 - lift;
    return `M${x1},${y1} Q${mx.toFixed(1)},${my.toFixed(1)} ${x2},${y2}`;
  }

  // ---------------------------------------------------------------- page
  function mountPage() {
    const W = window.WORLD;
    $("#app").innerHTML = `
      <div class="page-head"><div><h1>Security Globe</h1><p class="subtitle muted">Mit welchen Ländern dein Netz spricht (AdGuard) und was dein Gateway blockiert hat (UniFi).</p></div>
        <div class="controls">
          <label class="ag-filter"><span class="sr-only">Gerät</span><select id="w-client"><option value="">Alle Geräte</option></select></label>
          <div class="seg" role="group" aria-label="Zeitraum" id="w-range">${[1, 6, 24, 48].map((h) => `<button data-h="${h}" aria-pressed="${world.hours === h}">${h} h</button>`).join("")}</div>
        </div></div>
      <div id="w-banner"></div>
      <section class="grid kpis" id="w-kpis"></section>
      <section class="card world-card">
        <div class="card-head"><div class="chips" role="group" aria-label="Art" id="w-show">${Object.entries(DIR).map(([k, [l, col]]) =>
          `<button class="chip" data-k="${k}" aria-pressed="${!!world.show[k]}"><i class="sw" style="background:${col}"></i>${l}</button>`).join("")}</div>
          <div class="w-head-r"><div class="seg" role="group" aria-label="Ansicht" id="w-mode">${[["flat", "Flat"], ["globe", "Globe"]].map(([k, l]) =>
            `<button data-m="${k}" aria-pressed="${world.mode === k}">${l}</button>`).join("")}</div>
          <span class="muted"><span class="live-dot" aria-hidden="true"></span>live</span></div></div>
        <div class="world-wrap" id="w-map">
          <div class="globe-host" id="w-globe" hidden></div>
          <svg viewBox="0 0 ${W.w} ${W.h}" role="img" aria-label="Weltkarte" preserveAspectRatio="xMidYMid meet">
            <g class="land">${Object.entries(W.countries).filter(([, c]) => c.d).map(([cc, c]) => `<path data-cc="${cc}" d="${c.d}"/>`).join("")}</g>
            <g class="arcs" id="w-arcs"></g><g id="w-home"></g><g class="marks" id="w-marks"></g>
          </svg>
          <div class="zoom-ctl" role="group" aria-label="Zoom">
            <button data-z="in" title="Hineinzoomen">+</button><button data-z="out" title="Herauszoomen">−</button>
            <button data-z="reset" title="Ganze Welt">${icon("globe")}</button></div>
          <div class="tooltip" id="w-tip"></div>
        </div>
        <div class="legend-row"><span><i class="sw" style="background:${C.cyan}"></i>Anfragen: eigenes Gerät → Land der aufgelösten Adresse (AdGuard)</span>
          <span><i class="sw" style="background:${C.rose}"></i>Blockiert: vom UniFi-Gateway abgewiesen, ein- und ausgehend</span>
          <span>Farbe eines Landes: wie viele Anfragen; Dicke des Bogens: wie viel Verkehr</span></div>
      </section>
      <section class="grid cols-2" style="margin-top:16px">
        <div class="card"><div class="card-head"><h2 style="margin:0">Länder</h2><span class="muted" id="w-cty-sub"></span></div><div class="rank w-rank" id="w-cty"></div></div>
        <div class="card"><div class="card-head"><h2 style="margin:0">Live</h2><span class="muted">neueste zuerst</span></div><ol class="ticker" id="w-ticker"></ol></div>
      </section>
      <section class="grid cols-2" style="margin-top:16px">
        <div class="card"><div class="card-head"><h2 style="margin:0">Geräte</h2><span class="muted">meiste Anfragen</span></div><div class="rank w-rank" id="w-cli"></div></div>
        <div class="card"><div class="card-head"><h2 style="margin:0">Domains</h2><span class="muted">meiste Anfragen</span></div><div class="rank w-rank" id="w-dom"></div></div>
      </section>
      <section class="card" style="margin-top:16px"><div class="card-head"><h2 style="margin:0">Blockiert vom Gateway</h2><span class="muted">neueste zuerst</span></div><ol class="ticker" id="w-blocks"></ol></section>`;

    $("#w-range").addEventListener("click", (e) => {
      const b = e.target.closest("[data-h]"); if (!b) return;
      world.hours = +b.dataset.h; store.set("hours", world.hours);
      $("#w-range").querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", x === b));
      load();
    });
    $("#w-client").addEventListener("change", (e) => { world.client = e.target.value; load(); });
    $("#w-show").addEventListener("click", (e) => {
      const b = e.target.closest("[data-k]"); if (!b) return;
      world.show[b.dataset.k] = !world.show[b.dataset.k]; store.set("show", world.show);
      b.setAttribute("aria-pressed", world.show[b.dataset.k]);
      render();
    });
    $("#w-mode").addEventListener("click", (e) => { const b = e.target.closest("[data-m]"); if (b) setMode(b.dataset.m); });
    const map = $("#w-map"), tip = $("#w-tip");
    map.addEventListener("mousemove", (e) => {
      if (world.mode === "globe") return;
      const cc = e.target.closest("[data-cc]")?.dataset.cc;
      if (!cc || !world.byCc[cc]) { tip.classList.remove("show"); setFocus(null); return; }
      setFocus(cc); showTip(cc, e.clientX, e.clientY);
    });
    map.addEventListener("mouseleave", () => { tip.classList.remove("show"); setFocus(null); });
    $("#w-cty").addEventListener("mouseover", (e) => setFocus(e.target.closest("[data-cc]")?.dataset.cc || null));
    $("#w-cty").addEventListener("mouseleave", () => setFocus(null));
    $("#w-cty").addEventListener("click", (e) => { const r = e.target.closest("[data-cc]"); if (r) zoomTo(r.dataset.cc); });
    initZoom();
    if (world.mode === "globe") setMode("globe");
  }

  function showTip(cc, x, y) {
    const tip = $("#w-tip"), map = $("#w-map"), c = world.byCc[cc];
    const row = (col, l, v) => (v ? `<div class="tt-row"><span><i class="sw" style="background:${col}"></i>${l}</span><b>${v}</b></div>` : "");
    tip.innerHTML = `<div class="tt-time">${esc(ccName(cc))}</div>
      ${row(C.cyan, "Anfragen", c.out_n ? `${nf(c.out_n)} × · ${nf(c.devices)} Geräte` : "")}
      ${row(C.rose, "Blockiert eingehend", c.blocked_in ? `${nf(c.blocked_in)} ×` : "")}
      ${row(C.rose, "Blockiert ausgehend", c.blocked_out ? `${nf(c.blocked_out)} ×` : "")}
      ${c.domains?.length ? `<div class="tt-list">${c.domains.slice(0, 4).map((d) => `<div>${esc(d.name)} <span class="muted">${nf(d.n)}×</span></div>`).join("")}</div>` : ""}
      ${c.clients?.length ? `<div class="tt-list muted">${c.clients.slice(0, 3).map((x) => esc(x.name)).join(" · ")}</div>` : ""}
      ${c.blocked?.length ? `<div class="tt-list tt-blocked">${c.blocked.slice(0, 3).map((b) => `<div><div>${b.dir === "in" ? "von außen" : "nach außen"} → ${esc(b.target || "Gateway")}${b.port ? ` · Port ${b.port}` : ""}</div>
        <div class="muted">${nf(b.n)}× · ${esc(b.by || "")}${b.sources > 1 ? ` · ${b.sources} Adressen` : ""}</div></div>`).join("")}</div>` : ""}`;
    const r = map.getBoundingClientRect();
    tip.style.left = `${Math.max(4, Math.min(x - r.left + 14, r.width - tip.offsetWidth - 4))}px`;
    tip.style.top = `${Math.max(4, y - r.top - tip.offsetHeight - 12)}px`;
    tip.classList.add("show");
  }

  function setFocus(cc) {
    if (world.focus === cc) return;
    world.focus = cc;
    world.globe?.setFocus(cc);
    $("#w-map")?.classList.toggle("focusing", !!cc);
    document.querySelectorAll("#w-map [data-cc], #w-cty [data-cc]").forEach((n) => n.classList.toggle("hl", n.dataset.cc === cc));
  }

  // ---------------------------------------------------------------- flat map zoom (viewBox)
  const ZMAX = 12;
  function applyView() {
    const W = window.WORLD, svg = $("#w-map svg"), v = world.view;
    svg.setAttribute("viewBox", `${v.x.toFixed(2)} ${v.y.toFixed(2)} ${v.w.toFixed(2)} ${v.h.toFixed(2)}`);
    svg.style.setProperty("--s", (v.w / W.w).toFixed(4));
  }
  function clampView(v) {
    const W = window.WORLD;
    v.w = Math.min(W.w, Math.max(W.w / ZMAX, v.w)); v.h = v.w * W.h / W.w;
    v.x = Math.min(W.w - v.w, Math.max(0, v.x)); v.y = Math.min(W.h - v.h, Math.max(0, v.y));
    return v;
  }
  function zoomAt(f, px, py) {
    const v = world.view, W = window.WORLD, cw = Math.min(W.w, Math.max(W.w / ZMAX, v.w / f)), k = v.w / cw;
    world.view = clampView({ x: px - (px - v.x) / k, y: py - (py - v.y) / k, w: cw, h: 0 });
    applyView();
  }
  function zoomTo(cc) {
    if (world.globe) { world.globe.zoomTo(cc); setFocus(cc); return; }
    const W = window.WORLD, c = W.countries[cc]?.c; if (!c) return;
    const w = W.w / 5;
    world.view = clampView({ x: c[0] - w / 2, y: c[1] - (w * W.h / W.w) / 2, w, h: 0 });
    applyView(); setFocus(cc);
  }
  function initZoom() {
    const W = window.WORLD, svg = $("#w-map svg");
    world.view = { x: 0, y: 0, w: W.w, h: W.h }; applyView();
    $("#w-map .zoom-ctl").addEventListener("click", (e) => {
      const b = e.target.closest("[data-z]"); if (!b) return;
      if (world.globe) { if (b.dataset.z === "reset") world.globe.reset(); else world.globe.zoomBy(b.dataset.z === "in" ? 1.6 : 1 / 1.6); return; }
      const v = world.view;
      if (b.dataset.z === "reset") { world.view = { x: 0, y: 0, w: W.w, h: W.h }; applyView(); }
      else zoomAt(b.dataset.z === "in" ? 1.6 : 1 / 1.6, v.x + v.w / 2, v.y + v.h / 2);
    });
    const toMap = (e) => { const r = svg.getBoundingClientRect(), v = world.view; return [v.x + (e.clientX - r.left) / r.width * v.w, v.y + (e.clientY - r.top) / r.height * v.h]; };
    svg.addEventListener("wheel", (e) => {
      if (e.deltaY > 0 && world.view.w >= W.w - 0.1) return;
      e.preventDefault(); const [px, py] = toMap(e); zoomAt(Math.exp(-e.deltaY * 0.0018), px, py);
    }, { passive: false });
    let last = null;
    svg.addEventListener("pointerdown", (e) => { last = { x: e.clientX, y: e.clientY }; svg.setPointerCapture(e.pointerId); });
    svg.addEventListener("pointermove", (e) => {
      if (!last) return;
      const r = svg.getBoundingClientRect(), v = world.view;
      world.view = clampView({ x: v.x - (e.clientX - last.x) / r.width * v.w, y: v.y - (e.clientY - last.y) / r.height * v.h, w: v.w, h: 0 });
      last = { x: e.clientX, y: e.clientY }; applyView();
    });
    svg.addEventListener("pointerup", () => { last = null; });
  }

  // ---------------------------------------------------------------- globe
  let globeLoad = null;
  const loadScript = (src) => new Promise((ok, fail) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = () => fail(new Error(src)); document.head.appendChild(s); });
  function ensureGlobe() {
    globeLoad ||= (async () => {
      if (!window.d3?.geoOrthographic) { await loadScript("vendor/d3-array.min.js"); await loadScript("vendor/d3-geo.min.js"); }
      if (!window.WORLD_GEO) await loadScript("sonar/world-geo.js");
      if (!window.SonarGlobe) await loadScript("sonar/globe.js");
    })();
    return globeLoad;
  }
  async function setMode(m) {
    world.mode = m; store.set("mode", m);
    $("#w-mode").querySelectorAll("[data-m]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.m === m));
    const map = $("#w-map"), host = $("#w-globe"), tip = $("#w-tip");
    tip.classList.remove("show");
    if (m !== "globe") { world.globe?.destroy(); world.globe = null; host.hidden = true; map.classList.remove("globe-mode"); return; }
    map.classList.add("globe-mode"); host.hidden = false;
    try { await ensureGlobe(); } catch (e) { host.innerHTML = `<div class="empty">Der Globus konnte nicht laden.</div>`; return; }
    if (world.mode !== "globe" || world.globe) return;
    world.globe = window.SonarGlobe.mount(host, {
      onHover(cc, x, y) { if (world.byCc[cc]) { setFocus(cc); showTip(cc, x, y); } },
      onLeave() { tip.classList.remove("show"); setFocus(null); },
      onClick(cc) { zoomTo(cc); },
      onZoom() {},
    });
    render();
  }

  // ---------------------------------------------------------------- data
  async function load() {
    let d;
    try {
      const r = await fetch(`api/world?hours=${world.hours}&client=${encodeURIComponent(world.client)}`);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      d = await r.json();
    } catch (e) { $("#w-banner").innerHTML = `<div class="banner err">${icon("octagon")}<span>Keine Daten: ${esc(e.message)}</span></div>`; return; }
    world.data = d;
    world.byCc = Object.fromEntries(d.countries.map((c) => [c.cc, c]));
    $("#w-banner").innerHTML = d.unifi ? "" : `<div class="banner">${icon("shield")}<span>UniFi ist nicht verbunden: In der .env UNIFI_URL und UNIFI_API_KEY setzen, dann erscheinen auch die blockierten Verbindungen.</span></div>`;
    const sel = $("#w-client"), cur = sel.value;
    sel.innerHTML = `<option value="">Alle Geräte</option>` + d.all_clients.map((c) => `<option value="${esc(c.client)}">${esc(c.name)}</option>`).join("");
    sel.value = cur;
    const t = d.totals, per = world.hours === 1 ? "die letzte Stunde" : `die letzten ${world.hours} Stunden`;
    const kpi = (ic, label, v, sub) => `<div class="card compact kpi"><div class="label">${icon(ic)}${label}</div><div class="value">${v}</div><div class="sub">${sub}</div></div>`;
    $("#w-kpis").innerHTML =
      kpi("globe", "Länder", nf(t.countries), per) +
      kpi("arrow-up-right", "Anfragen", nf(t.queries), `${nf(t.devices)} Geräte`) +
      kpi("octagon", "AdGuard", nf(t.blocked), "Anfragen blockiert") +
      kpi("arrow-down-left", "Von außen", nf(t.blocks_in), "vom Gateway blockiert") +
      kpi("shield", "Nach außen", nf(t.blocks_out), "vom Gateway blockiert");
    render(); lists();
  }

  function render() {
    const d = world.data, W = window.WORLD;
    if (!d) return;
    const home = W.countries[d.home]?.c || [512, 60];
    const max = Math.max(1, ...d.countries.map((c) => c.bytes));
    const lvl = (b) => (b > 0 ? Math.log10(1 + b) / Math.log10(1 + max) : 0);
    const maxB = Math.max(1, ...d.countries.map((c) => c.blocked_n || 0));
    const lvlB = (n) => Math.log10(1 + n) / Math.log10(1 + maxB);
    document.querySelectorAll("#w-map .land path").forEach((p) => {
      const c = world.byCc[p.dataset.cc];
      const on = c && ((world.show.out && c.out_n) || (world.show.blocked && c.blocked_n));
      p.style.fill = on && c.bytes && world.show.out ? `rgba(57, 216, 244, ${(0.12 + 0.5 * lvl(c.bytes)).toFixed(3)})` : on ? "rgba(251, 113, 133, 0.12)" : "";
      p.classList.toggle("home", p.dataset.cc === d.home);
    });
    const arcs = [], garcs = [];
    for (const c of d.countries) {
      const to = W.countries[c.cc]?.c;
      if (c.cc === d.home) continue;
      if (world.show.out && c.out_n) {
        const w = 0.6 + 2.4 * lvl(c.bytes);
        if (to) arcs.push(`<path data-cc="${c.cc}" class="arc out" d="${arcPath(home, to, "out")}" style="stroke:${C.cyan};stroke-width:${w.toFixed(2)}"/>`);
        garcs.push({ cc: c.cc, kind: "out", w: 0.8 + 2.6 * lvl(c.bytes) });
      }
      if (world.show.blocked && c.blocked_n) {
        const w = 0.6 + 2.4 * lvlB(c.blocked_n);
        if (to) arcs.push(`<path data-cc="${c.cc}" class="arc blocked" d="${arcPath(to, home, "blocked")}" style="stroke:${C.rose};stroke-width:${w.toFixed(2)}"/>`);
        garcs.push({ cc: c.cc, kind: "blocked", w: 0.8 + 2.6 * lvlB(c.blocked_n) });
      }
    }
    $("#w-arcs").innerHTML = arcs.join("");
    $("#w-marks").innerHTML = d.countries.filter((c) => W.countries[c.cc]?.c && !W.countries[c.cc].d && c.cc !== d.home).map((c) => {
      const [x, y] = W.countries[c.cc].c;
      return `<circle class="cmark" data-cc="${c.cc}" cx="${x}" cy="${y}" style="fill:${c.out_n ? C.cyan : C.rose}"><title>${esc(ccName(c.cc))}</title></circle>`;
    }).join("");
    $("#w-home").innerHTML = `<circle class="home-ring" cx="${home[0]}" cy="${home[1]}" r="7"/><circle class="home-dot" cx="${home[0]}" cy="${home[1]}" r="3"/>`;
    if (world.globe) {
      const G = window.WORLD_GEO, has = new Set(G.features.map((f) => f.id));
      // the globe colours countries by "bytes"; use queries, and blocked-only countries stay rose
      world.globe.setData({ home: d.home, byCc: world.byCc, show: { out: world.show.out, in: false, blocked: world.show.blocked },
        lvl, name: ccName, arcs: garcs,
        dots: d.countries.filter((c) => c.cc !== d.home && G.labels[c.cc] && !has.has(c.cc)).map((c) => c.cc) });
    }
  }

  function lists() {
    const d = world.data;
    const cs = d.countries.slice().sort((a, b) => (b.out_n + (b.blocked_n || 0)) - (a.out_n + (a.blocked_n || 0)));
    const max = Math.max(1, ...cs.map((c) => c.out_n + (c.blocked_n || 0)));
    $("#w-cty-sub").textContent = `${cs.length} Länder${d.totals.unknown ? ` · ${nf(d.totals.unknown)} Anfragen ohne Land` : ""}`;
    $("#w-cty").innerHTML = cs.length ? cs.slice(0, 25).map((c) => `
      <div class="rank-row w-row" data-cc="${c.cc}" tabindex="0"><div class="rank-main"><div class="rank-name"><span class="cc">${esc(c.cc)}</span>${esc(ccName(c.cc))}${c.cc === d.home ? ` <span class="muted">(Zuhause)</span>` : ""}</div>
        <div class="cell-sub">${[c.out_n ? `${nf(c.out_n)} Anfragen` : "", c.blocked_n ? `<span class="t-critical">${nf(c.blocked_n)} blockiert</span>` : ""].filter(Boolean).join(" · ")}${c.domains?.[0] ? ` · ${esc(c.domains[0].name)}` : ""}</div></div>
        <div class="rank-bar">${meter(100 * (c.out_n + (c.blocked_n || 0)) / max)}</div><span class="num rank-n">${nf(c.out_n + (c.blocked_n || 0))}</span></div>`).join("")
      : `<div class="empty">Noch keine Daten in diesem Zeitraum.</div>`;
    $("#w-ticker").innerHTML = d.recent.length ? d.recent.map((r) => `<li><span class="muted num">${hhmm(r.ts)}</span><i class="sw" style="background:${C.cyan}"></i>
      <span class="t-main">${esc(r.name)} → ${esc(r.domain)}</span><span class="t-cc">${esc(r.cc)}</span><span class="t-b muted"></span></li>`).join("") : `<li class="empty">Noch nichts.</li>`;
    const cmax = Math.max(1, ...d.clients.map((c) => c.n));
    $("#w-cli").innerHTML = d.clients.length ? d.clients.map((c) => `<div class="rank-row"><div class="rank-main"><div class="rank-name">${esc(c.name)}</div>
      <div class="cell-sub">${nf(c.n)} Anfragen · ${c.countries} Länder</div></div><div class="rank-bar">${meter(100 * c.n / cmax)}</div><span class="num rank-n">${nf(c.n)}</span></div>`).join("") : `<div class="empty">Keine Daten</div>`;
    const dmax = Math.max(1, ...d.domains.map((x) => x.n));
    $("#w-dom").innerHTML = d.domains.length ? d.domains.map((x) => `<div class="rank-row"><div class="rank-main"><div class="rank-name">${esc(x.name)}</div>
      <div class="cell-sub">${x.cc ? `<span class="cc">${esc(x.cc)}</span>${esc(ccName(x.cc))}` : "ohne Land"}</div></div><div class="rank-bar">${meter(100 * x.n / dmax)}</div><span class="num rank-n">${nf(x.n)}</span></div>`).join("") : `<div class="empty">Keine Daten</div>`;
    $("#w-blocks").innerHTML = d.recent_blocks.length ? d.recent_blocks.map((b) => `<li><span class="muted num">${hhmm(b.ts)}</span><i class="sw" style="background:${C.rose}"></i>
      <span class="t-main">${b.dir === "in" ? `${esc(b.ip)} → ${esc(b.target || "Gateway")}` : `${esc(b.target)} → ${esc(b.ip)}`}${b.port ? ` · Port ${b.port}` : ""} <span class="muted">${esc(b.by || "")}</span></span>
      <span class="t-cc">${esc(b.cc || "")}</span><span class="t-b muted">${b.dir === "in" ? "ein" : "aus"}</span></li>`).join("") : `<li class="empty">${d.unifi ? "Nichts blockiert in diesem Zeitraum." : "UniFi nicht verbunden."}</li>`;
  }

  mountPage();
  load();
  setInterval(load, 30000);
})();

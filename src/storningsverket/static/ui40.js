/* v0.4.0 UI: ATC-sektorer, DEBUG, första-start-guide, dygnsrapport,
 * följande målrutor, STÄNG MÅLRUTOR, jammer-markör, ljud, ✕-knappar. */
(function () {
  const T = () => window.STV_TERMS || {};
  const CLOSE_ALL = () => T().closeAllCards || "STÄNG MÅLRUTOR";

  function $(id) { return document.getElementById(id); }
  /* Whole device pixels for anything we place with transform/left/top: fractional offsets blur text,
     especially at 125 % / 150 % Windows scaling. */
  function snap(v) { const d = window.devicePixelRatio || 1; return Math.round(v * d) / d; }
  function show(el, on) {
    if (!el) return;
    el.classList.toggle("hidden", !on);
    el.setAttribute("aria-hidden", on ? "false" : "true");
  }
  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function extLink(url, label) {
    let host = "";
    try { host = new URL(url).hostname.replace(/^www\./, ""); } catch (e) { host = ""; }
    const txt = label ? String(label) : (host ? host.toUpperCase() : "KÄLLA");
    return '<a class="ext-link" href="' + escapeHtml(url) + '" target="_blank" rel="noopener noreferrer" title="' + escapeHtml(url) + '">' + escapeHtml(txt) + ' <span aria-hidden="true">↗</span></a>';
  }


  /* ---- Generic ✕ / data-close ---- */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-close]");
    if (!b) return;
    const which = b.getAttribute("data-close");
    if (which === "trend" && window.STV && window.STV.ACTIONS.trend) window.STV.runAction("trend");
    else if (which === "debug") show($("debug-dlg"), false);
    else if (which === "report") show($("rep-dlg"), false);
    else if (which === "wizard") show($("wiz-dlg"), false);
    else if (which === "osint") show($("osint-dlg"), false);
    else if (which === "cases") show($("cases-dlg"), false);
    else if (which === "quality") show($("qual-dlg"), false);
  });

  /* ---- Window manager: one shared z-order for every window ----
     Each top-level window (REGLAGE, MOTTAGARE, DYGNSRAPPORT, LÄGESSTATISTIK, HJÄLP, all dialogs)
     comes to the front when it opens and when it is clicked or focused. The radio window opened by
     LYSSNA is therefore always on top. Context menu and toasts stay above all windows. */
  const WM_BASE = 1700, WM_MAX = 7900;
  let wmTop = WM_BASE;
  function wmWindows() {
    return [...document.querySelectorAll("body > [role=dialog]")].filter((el) => !el.classList.contains("follow-card"));
  }
  function bringToFront(el) {
    if (!el) return;
    if (Number(el.style.zIndex) === wmTop && wmTop > WM_BASE) return;
    if (wmTop >= WM_MAX) {  // renumber, keeping the current order
      const order = wmWindows().filter((w) => w.style.zIndex).sort((a, b) => Number(a.style.zIndex) - Number(b.style.zIndex));
      wmTop = WM_BASE;
      order.forEach((w) => { w.style.zIndex = String(++wmTop); });
    }
    el.style.zIndex = String(++wmTop);
  }
  (function initWindowManager() {
    const seen = new WeakSet();
    const watch = (el) => {
      if (seen.has(el)) return;
      seen.add(el);
      new MutationObserver(() => { if (!el.classList.contains("hidden")) bringToFront(el); })
        .observe(el, { attributes: true, attributeFilter: ["class"] });
      el.addEventListener("pointerdown", () => bringToFront(el), true);
      el.addEventListener("focusin", () => bringToFront(el));
    };
    wmWindows().forEach(watch);
    /* Målrutor (aircraft/vessel/airport/ATC boxes) take part in the same order: their layer is
       lifted out of the isolated map pane into a fixed layer over the map, so an opened or
       clicked målruta can come above REGLAGE and the other windows (and they above it). */
    const stack = $("follow-stack"), pane = $("c2-pane");
    if (stack && pane) {
      document.body.appendChild(stack);
      stack.style.position = "fixed";
      const fit = () => {
        const r = pane.getBoundingClientRect();
        const vis = r.width > 0 && r.height > 0 && getComputedStyle(pane).display !== "none";
        stack.style.display = vis ? "" : "none";
        stack.style.left = r.left + "px"; stack.style.top = r.top + "px";
        stack.style.width = r.width + "px"; stack.style.height = r.height + "px";
        stack.style.right = "auto"; stack.style.bottom = "auto";
      };
      fit();
      if (typeof ResizeObserver === "function") new ResizeObserver(fit).observe(pane);
      window.addEventListener("resize", fit);
      stack.addEventListener("pointerdown", () => bringToFront(stack), true);
    }
  })();

  /* ---- Follow-target info cards ---- */
  const cards = []; // {kind, key, el}
  function cardId(kind, key) { return kind + ":" + key; }
  function recordOf(kind, key) {
    const stv = window.STV;
    if (!stv) return null;
    if (kind === "ac") return (stv.state.aircraft || []).find((a) => String(a.icao) === String(key)) || null;
    return (stv.state.vessels || []).find((v) => String(v.mmsi) === String(key)) || null;
  }
  function sourcesLine(r) {
    const src = (window.STV && window.STV.fmtSource) ? window.STV.fmtSource(r.source) : (r.source || "");
    const list = (r.sources || (src ? String(src).split(" + ") : [])).filter(Boolean);
    if (list.length > 1) return "Ses av " + list.length + " källor: " + list.join(", ");
    if (list.length === 1 || src) return "Källa: " + (list[0] || src);
    return "";
  }
  function cardHtml(kind, r) {
    const h = window.STV && window.STV.hoverHtml && window.STV.hoverHtml({ kind, key: kind === "ac" ? r.icao : r.mmsi, pinned: true }, r);
    const ses = sourcesLine(r);
    // one source is already the KÄLLA row; only add the line when several sources see the target
    return (h || "") + (ses && ses.startsWith("Ses av") ? '<div class="hc-src">' + escapeHtml(ses) + "</div>" : "") +
      '<div class="hc-actions"><button type="button" class="copy-btn">KOPIERA</button></div>';
  }
  /* Pinned målrutor follow their target through STV.anchorBox (app.js): positioned in the map's
     own render frame with translate3d on whole pixels, sizes cached, no per-frame reflow. */
  function placeCard(card) {
    const stv = window.STV;
    if (!stv || !stv.anchorBox) return;
    stv.anchorBox(card.el, () => { const r = recordOf(card.kind, card.key); return r && r._lat != null ? [r._lng, r._lat] : null; });
  }
  function openCard(kind, key) {
    const stv = window.STV;
    const r0 = recordOf(kind, key);
    if (!r0) return;
    const id = cardId(kind, key);
    let card = cards.find((c) => c.id === id);
    const stack = $("follow-stack");
    if (!stack) return;
    if (!card) {
      const el = document.createElement("div");
      el.className = "follow-card";
      el.setAttribute("role", "dialog");
      el.innerHTML = '<button type="button" class="dlg-x" aria-label="Stäng" title="Stäng (Esc)">✕</button><div class="follow-body"></div>';
      el.querySelector(".dlg-x").addEventListener("click", () => closeCard(id));
      stack.appendChild(el);
      card = { id, kind, key, el };
      cards.push(card);
    }
    card.el.querySelector(".follow-body").innerHTML = cardHtml(kind, r0);
    if (kind === "ac" && !card.photoDone) { card.photoDone = true; paintPhoto(card, r0); }
    bringToFront(stack0());
    const copy = card.el.querySelector(".copy-btn");
    if (copy) copy.onclick = () => copyText(card.el.querySelector(".follow-body").innerText.trim());
    placeCard(card);
    paintCloseAll();
  }
  /* Aircraft photo (Planespotters.net): looked up once per opened card, never for every aircraft.
     The thumbnail is loaded straight from Planespotters (unchanged URL), credited to the
     photographer, and the image links to the photo page as their API terms require. */
  async function paintPhoto(card, r) {
    let el = card.el.querySelector(".ac-photo");
    if (!radioPrefs.aircraft_photos) { if (el) el.remove(); return; }
    if (!el) {
      el = document.createElement("div");
      el.className = "ac-photo";
      card.el.querySelector(".follow-body").after(el);
    }
    el.innerHTML = "<div class='ac-photo-ph'>HÄMTAR FOTO…</div>";
    r = r || recordOf(card.kind, card.key) || {};
    const q = "hex=" + encodeURIComponent(String(r.icao || card.key || "")) + "&reg=" + encodeURIComponent(String(r.reg || ""));
    let ph = null;
    try {
      const d = await (await fetch("/api/photo?" + q)).json();
      ph = d && d.ok ? d.photo : null;
    } catch (_) { ph = null; }
    if (!card.el.isConnected) return;
    if (!ph) { el.innerHTML = "<div class='ac-photo-ph'>INGET FOTO</div>"; return; }
    const src = ph.thumbnail_large || ph.thumbnail;
    el.innerHTML = "<a class='ac-photo-link' href='" + escapeHtml(ph.link) + "' target='_blank' title='Öppna fotot på Planespotters.net'>"
      + "<img alt='Foto av luftfartyget' referrerpolicy='strict-origin-when-cross-origin' src='" + escapeHtml(src) + "'></a>"
      + "<div class='ac-photo-cred'><a href='" + escapeHtml(ph.link) + "' target='_blank'>© " + escapeHtml(ph.photographer) + " / Planespotters.net</a></div>";
    const img = el.querySelector("img");
    img.addEventListener("error", () => { el.innerHTML = "<div class='ac-photo-ph'>INGET FOTO</div>"; });
  }
  function closeCard(id) {
    const i = cards.findIndex((c) => c.id === id);
    if (i < 0) return;
    if (window.STV && window.STV.unanchorBox) window.STV.unanchorBox(cards[i].el);
    cards[i].el.remove();
    cards.splice(i, 1);
    paintCloseAll();
  }
  function closeAllCards() {
    while (cards.length) closeCard(cards[0].id);
  }
  function paintCloseAll() {
    const b = $("close-all-cards");
    if (b) {
      b.textContent = CLOSE_ALL();
      b.classList.toggle("hidden", cards.length === 0);
    }
  }
  function tickCards() {
    cards.forEach((c) => {
      const r = recordOf(c.kind, c.key);
      if (!r) return;
      const body = c.el.querySelector(".follow-body");
      const html = cardHtml(c.kind, r);
      if (body && body.innerHTML !== html) {
        body.innerHTML = html;
        const copy = c.el.querySelector(".copy-btn");
        if (copy) copy.onclick = () => copyText(c.el.querySelector(".follow-body").innerText.trim());
      }
    });
    // content refresh never moves a box by itself; the anchor tracker places it (target may have moved)
    if (cards.length && window.STV && window.STV.placeAnchors) window.STV.placeAnchors();
  }
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); } catch (_) {
      const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); } finally { ta.remove(); }
    }
  }

  /* Click on aircraft/vessel pins a follow-card (does not replace others). */
  function hookMapClicks() {
    const stv = window.STV;
    if (!stv || !stv.map || hookMapClicks.done) return;
    hookMapClicks.done = true;
    stv.map.on("click", (e) => {
      // app.js also pins the hover card; we add a sticky follow-card beside it.
      const ac = stv.state && stv.state.hover;
      if (ac && ac.pinned && (ac.kind === "ac" || ac.kind === "vs")) openCard(ac.kind, ac.key);
    });
    if ($("close-all-cards")) $("close-all-cards").addEventListener("click", closeAllCards);
  }

  /* MapLibre throws "Style is not done loading" if a layer is added during start-up or a
     basemap switch; layer builders wait for the next idle event instead. */
  const styleWait = new Set();
  function styleReady(map, key, retry) {
    if (map.isStyleLoaded()) return true;
    if (!styleWait.has(key)) {
      styleWait.add(key);
      map.once("idle", () => { styleWait.delete(key); retry(); });
    }
    return false;
  }

  /* ---- ATC sectors ---- */
  let atcOn = false, atcData = null;
  function ensureAtcLayer() {
    const map = window.STV && window.STV.map;
    if (!map || map.getSource("atc")) return map;
    if (!styleReady(map, "atc", () => {
      const m = ensureAtcLayer();
      if (m && atcData && m.getSource("atc")) m.getSource("atc").setData({ type: "FeatureCollection", features: atcData.features || [] });
      if (m) setAtcVisible(atcOn);
    })) return null;
    map.addSource("atc", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    // ATC is a separate overlay drawn UNDER the always-on airport symbols; it never hides them.
    const below = map.getLayer("radio-pt") ? "radio-pt" : undefined;
    map.addLayer({
      id: "atc-fill", type: "fill", source: "atc", layout: { visibility: atcOn ? "visible" : "none" },
      paint: { "fill-color": ["match", ["get", "typ"], "CTR", "#3dffc8", "TMAS", "#5ad0ff", "#f5a623"], "fill-opacity": 0.12 },
    }, below);
    map.addLayer({
      id: "atc-line", type: "line", source: "atc", layout: { visibility: atcOn ? "visible" : "none" },
      paint: { "line-color": ["match", ["get", "typ"], "CTR", "#3dffc8", "TMAS", "#5ad0ff", "#f5a623"], "line-width": 1.2, "line-opacity": 0.8 },
    }, below);
    map.addLayer({
      id: "atc-label", type: "symbol", source: "atc", minzoom: 3.5,
      layout: {
        visibility: atcOn ? "visible" : "none",
        "text-field": ["get", "name"], "text-size": ["interpolate", ["linear"], ["zoom"], 4, 9, 8, 11], "text-font": ["Noto Sans Regular"],
        "text-letter-spacing": 0.05, "text-max-width": 8, "text-padding": 4,
      },
      paint: {
        "text-color": ["match", ["get", "typ"], "CTR", "#3dffc8", "TMAS", "#8fdcff", "#f5c36a"],
        "text-halo-color": "#0b0f0d", "text-halo-width": 1.2,
      },
    }, below);
    map.on("click", "atc-fill", (e) => {
      // a click on an airport symbol opens the airport, not the sector underneath
      if (map.getLayer("radio-pt") && map.queryRenderedFeatures(e.point, { layers: ["radio-pt"] }).length) return;
      // an aircraft/vessel/alarm symbol under the pointer opens its own target box, not the sector too
      if (window.STV && window.STV.pickFeature && window.STV.pickFeature(e.point, 14)) return;
      const f = e.features && e.features[0];
      if (f) openAtcBox(f, e.lngLat, (e.features || []).slice(1));
    });
    map.on("mouseenter", "atc-fill", () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "atc-fill", () => { map.getCanvas().style.cursor = ""; });
    return map;
  }
  async function loadAtc() {
    const res = await fetch("/api/atc/sectors");
    atcData = await res.json();
    const map = ensureAtcLayer();
    if (map && map.getSource("atc")) map.getSource("atc").setData({ type: "FeatureCollection", features: atcData.features || [] });
    return atcData;
  }
  function setAtcVisible(on) {
    atcOn = !!on;
    try { window.localStorage.setItem("stv.atc", atcOn ? "1" : "0"); } catch (_) { /* ignore */ }
    const map = window.STV && window.STV.map;
    if (map && map.getLayer("atc-fill")) {
      map.setLayoutProperty("atc-fill", "visibility", atcOn ? "visible" : "none");
      map.setLayoutProperty("atc-line", "visibility", atcOn ? "visible" : "none");
      if (map.getLayer("atc-label")) map.setLayoutProperty("atc-label", "visibility", atcOn ? "visible" : "none");
    }
    if (atcOn && !atcData) loadAtc().catch(() => {});
    repaintControls();
  }
  function toggleAtc() {
    setAtcVisible(!atcOn);
  }
  function openAtcBox(f, lngLat, others) {
    const p = f.properties || {};
    const radio = typeof p.radio === "string" ? JSON.parse(p.radio || "[]") : (p.radio || []);
    const box = $("atc-box"), body = $("atc-box-body");
    if (!box || !body) return;
    const TYP = { TMAS: "TMA", ACCS: "ACC", CTR: "CTR" };
    let html = "<div class='hc-head atc-head'><span class='hc-tag'>" + escapeHtml(TYP[p.typ] || p.typ || "ATC") + "</span><span class='hc-title'>" + escapeHtml(p.name || "") + "</span></div>";
    html += "<div class='kv'>";
    if (p.icao) html += "<span>ICAO</span><span>" + escapeHtml(p.icao) + "</span>";
    html += "<span>Höjd</span><span>" + escapeHtml((p.lower || "—") + " – " + (p.upper || "—")) + "</span>";
    if (p.wef) html += "<span>WEF</span><span>" + escapeHtml(p.wef) + "</span>";
    const atcStreams = [];
    (radio || []).forEach((r) => {
      html += "<span>" + escapeHtml(r.call || r.role) + "</span><span>" + escapeHtml((r.freqs || []).join(" / ") || "—") + "</span>";
      (r.streams || []).forEach((x) => {
        atcStreams.push({ icao: r.icao || p.icao || "", name: x.name, freq: x.freq, key: x.key });
        html += "<span class='muted'>Flygradio Live</span><span>" + escapeHtml(x.freq) + " <span class='muted'>" + escapeHtml(x.name) + "</span>"
          + " <button type='button' class='atc-listen' data-key='" + escapeHtml(x.key || "") + "' data-i='" + (atcStreams.length - 1) + "' title='" + (radioPrefs.radio_player ? "Spela i STV:s mottagare" : "Öppnar flygradiolive.se i webbläsaren") + "'>LYSSNA</button></span>";
      });
    });
    html += "</div>";
    /* Sectors stacked at the same point (an ACC above a TMA, a TMA above a CTR): the top one is
       drawn over the others, so their channels are listed here and stay one click away. */
    const seen = new Set([p.name]), keys = new Set(atcStreams.map((x) => x.key));
    let more = "";
    (others || []).forEach((g) => {
      const q = g.properties || {};
      if (seen.has(q.name)) return;
      seen.add(q.name);
      const rr = typeof q.radio === "string" ? JSON.parse(q.radio || "[]") : (q.radio || []);
      let row = "";
      rr.forEach((r) => (r.streams || []).forEach((x) => {
        if (keys.has(x.key)) return;
        keys.add(x.key);
        atcStreams.push({ icao: r.icao || q.icao || "", name: x.name, freq: x.freq, key: x.key });
        row += "<span class='muted'>" + escapeHtml(r.call || r.role || "") + "</span><span>" + escapeHtml(x.freq) + " <span class='muted'>" + escapeHtml(x.name) + "</span>"
          + " <button type='button' class='atc-listen' data-key='" + escapeHtml(x.key || "") + "' data-i='" + (atcStreams.length - 1) + "' title='" + (radioPrefs.radio_player ? "Spela i STV:s mottagare" : "Öppnar flygradiolive.se i webbläsaren") + "'>LYSSNA</button></span>";
      }));
      if (row) more += "<span>" + escapeHtml((TYP[q.typ] || q.typ || "") + " " + (q.name || "")) + "</span><span class='muted'>" + escapeHtml((q.lower || "—") + " – " + (q.upper || "—")) + "</span>" + row;
    });
    if (more) html += "<div class='hc-sub muted'>ÄVEN HÄR (andra sektorer på samma plats)</div><div class='kv'>" + more + "</div>";
    html += "<div class='atc-actions'><button type='button' class='atc-copy' title='Kopiera sektor och frekvenser'>KOPIERA</button></div>";
    html += "<p class='note'>" + (atcStreams.length ? (radioPrefs.radio_player ? "LYSSNA spelar kanalen från Flygradio Live i STV:s mottagarfönster." : "LYSSNA öppnar Flygradio Live (flygradiolive.se) i webbläsaren.") : "Flygradio Live sänder inte den här sektorns kanaler.")
      + " Luftrumsdata: LFV (CC BY 4.0). Inte för navigering; kartläggning ungefärlig.</p>";
    body.innerHTML = html;
    const copyText = [(TYP[p.typ] || p.typ || "ATC") + " " + (p.name || ""), p.icao ? "ICAO " + p.icao : "", "Höjd " + (p.lower || "—") + " – " + (p.upper || "—")]
      .concat((radio || []).map((r) => (r.call || r.role || "") + ": " + ((r.freqs || []).join(" / ") || "—"))).filter(Boolean).join("\n");
    const cb = body.querySelector(".atc-copy");
    if (cb) cb.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(copyText); cb.textContent = "KOPIERAT"; } catch (_) { cb.textContent = "MARKERA OCH KOPIERA"; }
      setTimeout(() => { cb.textContent = "KOPIERA"; }, 1500);
    });
    body.querySelectorAll(".atc-listen").forEach((b) => b.addEventListener("click", () => listen(atcStreams[Number(b.dataset.i)] || {})));
    show(box, true);
    anchorFixed(box, lngLat);
  }
  /* ATC sector and airport boxes stay with the clicked point while the map moves. */
  function stack0() { return $("follow-stack"); }
  function anchorFixed(box, lngLat) {
    bringToFront(stack0());
    if (!lngLat || !window.STV || !window.STV.anchorBox) return;
    box.style.position = "absolute";
    const stack = $("follow-stack") || $("c2-pane");
    if (stack && box.parentElement !== stack) stack.appendChild(box);
    const ll = [lngLat.lng, lngLat.lat];
    window.STV.anchorBox(box, () => ll);
  }
  if ($("atc-box-close")) $("atc-box-close").addEventListener("click", () => show($("atc-box"), false));

  /* ---- FLYGPLATSER (Shift+F): base-map airports, always on; Flygradio Live stations + largest others ----
     ICAO-style chart symbols drawn as SVG: civil = ring with a runway bar, military = ring
     with runway bar and an inner ring, joint civil/military = civil symbol in a square frame. */
  /* FLYGPLATSER is part of the base map: ON by default and independent of the ATC layer.
     Shift+F hides it for this session only, so an old saved "off" can never hide it after an upgrade. */
  let radioOn = true, radioData = null, radioWaiting = false;
  try { window.localStorage.removeItem("stv.radio"); } catch (_) { /* ignore */ }
  const RADIO_COL = "#3dffc8";
  function radioSvg(kind) {
    const c = RADIO_COL, bg = "#0b0f0d";
    let inner = "<circle cx='16' cy='16' r='8.5' fill='" + bg + "' stroke='" + c + "' stroke-width='2'/>"
      + "<rect x='14.6' y='3.5' width='2.8' height='25' rx='0.6' fill='" + c + "' transform='rotate(35 16 16)'/>";
    if (kind === "militär") inner += "<circle cx='16' cy='16' r='4' fill='" + bg + "' stroke='" + c + "' stroke-width='1.6'/>";
    if (kind === "gemensam") inner = "<rect x='3.5' y='3.5' width='25' height='25' fill='none' stroke='" + c + "' stroke-width='1.4'/>" + inner;
    return "<svg xmlns='http://www.w3.org/2000/svg' width='32' height='32' viewBox='0 0 32 32'>" + inner + "</svg>";
  }
  function addRadioIcons(map) {
    return Promise.all(["civil", "militär", "gemensam"].map((k) => new Promise((resolve) => {
      const id = "rad-" + k;
      if (map.hasImage(id)) return resolve();
      const img = new Image(32, 32);
      img.onload = () => { if (!map.hasImage(id)) map.addImage(id, img, { pixelRatio: 2 }); resolve(); };
      img.onerror = () => resolve();
      img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(radioSvg(k));
    })));
  }
  async function ensureRadioLayer() {
    const map = window.STV && window.STV.map;
    if (!map || map.getSource("radio")) return map;
    if (!map.isStyleLoaded()) {
      if (!radioWaiting) { radioWaiting = true; map.once("idle", () => { radioWaiting = false; if (radioOn) paintRadioLayer(); }); }
      return null;
    }
    await addRadioIcons(map);
    if (map.getSource("radio")) return map;
    map.addSource("radio", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addLayer({
      id: "radio-pt", type: "symbol", source: "radio",
      layout: {
        visibility: radioOn ? "visible" : "none",
        // symbols always drawn (every zoom); labels give way to each other, streamed/large first
        "icon-image": ["concat", "rad-", ["get", "kind"]],
        "icon-size": ["interpolate", ["linear"], ["zoom"], 3, 0.7, 6, 0.85, 9, 1],
        "icon-allow-overlap": true, "icon-ignore-placement": true,
        "symbol-sort-key": ["get", "rank"],
        "text-field": ["step", ["zoom"], ["get", "icao"], 6.5,
          ["format", ["get", "icao"], { "text-font": ["literal", ["Noto Sans Bold"]] }, "\n", {}, ["get", "short"], { "font-scale": 0.85 }]],
        "text-font": ["Noto Sans Regular"], "text-size": ["interpolate", ["linear"], ["zoom"], 3, 9, 7, 10.5],
        "text-offset": [0, 1.1], "text-anchor": "top",
        "text-optional": true, "text-padding": 3, "text-allow-overlap": false,
      },
      paint: {
        "text-color": ["case", ["get", "stream"], "#bff5e4", "#9fc9b8"],
        "text-halo-color": "#0b0f0d", "text-halo-width": 1.3,
        "icon-opacity": ["case", ["get", "stream"], 1, 0.85],
      },
    });
    map.on("click", "radio-pt", (e) => {
      if (window.STV && window.STV.pickFeature && window.STV.pickFeature(e.point, 6)) return;  // a target right on top wins
      const f = e.features && e.features[0]; if (f) openRadioBox(f.properties, e.lngLat);
    });
    map.on("mouseenter", "radio-pt", () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "radio-pt", () => { map.getCanvas().style.cursor = ""; });
    return map;
  }
  function shortName(n) {
    return String(n || "").replace(/\b(Airport|Air Base|Flygplats|Airfield)\b/gi, "").replace(/\s+/g, " ").trim();
  }
  async function paintRadioLayer() {
    const map = await ensureRadioLayer();
    if (!map || !radioOn) return;
    try {
      if (!radioData) radioData = await (await fetch("/api/radio/airports")).json();
      (radioData.features || []).forEach((f) => { f.properties.short = shortName(f.properties.name); });
      if (map.getSource("radio")) map.getSource("radio").setData(radioData);
    } catch (_) { /* ignore */ }
  }
  function toggleRadioLayer() {
    radioOn = !radioOn;
    const map = window.STV && window.STV.map;
    if (map && map.getLayer("radio-pt")) map.setLayoutProperty("radio-pt", "visibility", radioOn ? "visible" : "none");
    if (radioOn) {
      paintRadioLayer().then(() => {
        const n = (radioData && radioData.features) || [];
        toast40("FLYGPLATSER: " + n.length + " flygplatser, " + n.filter((f) => f.properties.stream).length + " med ström på Flygradio Live");
      });
    } else show($("rad-box"), false);
    repaintControls();
  }
  function openRadioBox(p, lngLat) {
    const box = $("rad-box"), body = $("rad-box-body");
    if (!box || !body) return;
    const freqs = typeof p.freqs === "string" ? JSON.parse(p.freqs || "[]") : (p.freqs || []);
    const KIND = { civil: "CIVIL", "militär": "MILITÄR", gemensam: "CIVIL/MIL" };
    let html = "<div class='hc-head atc-head'><span class='hc-tag'>" + escapeHtml(p.icao || "") + "</span><span class='hc-title'>" + escapeHtml(p.name || "") + "</span></div>";
    const stream = !(p.stream === false || p.stream === "false");
    html += "<div class='kv'><span>Typ</span><span>" + escapeHtml(KIND[p.kind] || p.kind || "") + " flygplats</span>";
    if (p.country) html += "<span>Land</span><span>" + escapeHtml(p.country) + "</span>";
    freqs.forEach((f, i) => {
      html += "<span>" + escapeHtml(f.role_sv || f.role) + "</span><span>" + escapeHtml(f.freq) + " MHz <span class='muted'>" + escapeHtml(f.name || "") + "</span>"
        + (stream && radioPrefs.radio_player ? " <button type='button' class='rad-play' data-i='" + i + "' title='Spela i STV'>▶</button>" : "") + "</span>";
    });
    if (!freqs.length) html += "<span>Frekvens</span><span class='muted'>saknas i öppna data</span>";
    html += "</div>";
    html += "<div class='atc-actions'><button type='button' class='atc-copy rad-copy'>KOPIERA</button>"
      + (stream
        ? "<button type='button' class='atc-listen rad-listen' title='Öppnar flygradiolive.se i webbläsaren'>LYSSNA ↗</button>"
        : "<button type='button' class='atc-listen rad-listen-off' disabled aria-disabled='true' title='Ingen ström'>LYSSNA</button>") + "</div>";
    html += "<p class='note'>" + (!stream
      ? "Ingen ström på Flygradio Live för den här flygplatsen. Frekvenser från OurAirports (public domain), kan vara inaktuella; position från OurAirports."
      : (radioPrefs.radio_player
        ? "LYSSNA spelar stationens öppna ström direkt från Flygradio Live i STV:s mottagarfönster (inbyggd flygradio är PÅ i INSTÄLLNINGAR). Inget spelas in eller sparas."
        : "LYSSNA öppnar Flygradio Live (flygradiolive.se) i webbläsaren; STV spelar inte upp, bäddar in eller vidarebefordrar ljudet.")
        + " Frekvenser från Flygradio Live, position från OurAirports.") + " Inte för navigering.</p>";
    body.innerHTML = html;
    const text = [p.icao + " " + (p.name || "")].concat(freqs.map((f) => (f.role || "") + " " + f.freq + " MHz (" + (f.name || "") + ")")).join("\n");
    const cb = body.querySelector(".rad-copy");
    cb.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(text); cb.textContent = "KOPIERAT"; } catch (_) { cb.textContent = "MARKERA OCH KOPIERA"; }
      setTimeout(() => { cb.textContent = "KOPIERA"; }, 1500);
    });
    if (body.querySelector(".rad-listen")) body.querySelector(".rad-listen").addEventListener("click", () => {
      const f = freqs[0] || {};
      listen({ icao: p.icao, name: f.name || p.name, freq: f.freq, key: f.key || "" });
    });
    body.querySelectorAll(".rad-play").forEach((b) => b.addEventListener("click", () => {
      const f = freqs[Number(b.dataset.i)] || {};
      listen({ icao: p.icao, name: f.name || p.name, freq: f.freq, key: f.key || "" });
    }));
    // Future in-app player: fill #rad-player here (kept empty and hidden for now).
    show(box, true);
    if (lngLat && window.STV && window.STV.anchorBox) anchorFixed(box, lngLat);
    else {
      if (window.STV && window.STV.unanchorBox) window.STV.unanchorBox(box);
      const pt = { x: 46, y: 46 };
      const host = $("follow-stack") || $("c2-pane");
      if (host && box.parentElement !== host) host.appendChild(box);
      const W = host ? host.clientWidth : window.innerWidth, H = host ? host.clientHeight : window.innerHeight;
      const x = Math.round(Math.max(8, Math.min(pt.x + 14, W - 340))), y = Math.round(Math.max(8, Math.min(pt.y + 14, H - 280)));
      box.style.position = "absolute";
      box.style.transform = "translate(" + snap(x) + "px," + snap(y) + "px)";
    }
  }
  if ($("rad-box-close")) $("rad-box-close").addEventListener("click", () => show($("rad-box"), false));

  /* ---- Inbyggd flygradio (opt-in in INSTÄLLNINGAR) ----
     Plays the public Flygradio Live stream directly from their server in an STV window. The
     address is resolved per click (/api/radio/resolve reads their page); nothing is proxied,
     recorded or cached. One stream at a time; closing the window stops it and drops the
     connection. */
  const radioPrefs = { radio_player: true, aircraft_photos: true };
  async function loadPrefs() {
    try { Object.assign(radioPrefs, await (await fetch("/api/prefs")).json()); } catch (_) { /* ignore */ }
    paintPrefButton();
    return radioPrefs;
  }
  function paintPrefButton() {
    repaintControls();  // REGLAGE "INBYGGD FLYGRADIO" shares this one state
    const b = $("set-radio-player");
    if (!b) return;
    b.setAttribute("aria-pressed", radioPrefs.radio_player ? "true" : "false");
    b.classList.toggle("on", !!radioPrefs.radio_player);
    b.textContent = "INBYGGD FLYGRADIO: " + (radioPrefs.radio_player ? "PÅ" : "AV");
    const ph = $("set-photos");
    if (ph) {
      ph.setAttribute("aria-pressed", radioPrefs.aircraft_photos ? "true" : "false");
      ph.classList.toggle("on", !!radioPrefs.aircraft_photos);
      ph.textContent = "FLYGPLANSFOTON: " + (radioPrefs.aircraft_photos ? "PÅ" : "AV");
    }
  }
  async function setPhotosPref(on) {
    radioPrefs.aircraft_photos = !!on;
    paintPrefButton();
    try {
      const r = await fetch("/api/prefs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ aircraft_photos: !!on }) });
      Object.assign(radioPrefs, await r.json());
    } catch (_) { /* ignore */ }
    paintPrefButton();
    cards.forEach((c) => { if (c.kind === "ac") paintPhoto(c); });
  }
  if ($("set-photos")) $("set-photos").addEventListener("click", () => setPhotosPref(!radioPrefs.aircraft_photos));
  async function setRadioPlayerPref(on) {
    radioPrefs.radio_player = !!on;
    paintPrefButton();
    try {
      const r = await fetch("/api/prefs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ radio_player: !!on }) });
      Object.assign(radioPrefs, await r.json());
    } catch (_) { /* ignore */ }
    paintPrefButton();
    if (!radioPrefs.radio_player) stopRadio(true);
    toast40("INBYGGD FLYGRADIO: " + (radioPrefs.radio_player ? "PÅ — LYSSNA spelar i STV" : "AV — LYSSNA öppnar flygradiolive.se"));
  }
  if ($("set-radio-player")) $("set-radio-player").addEventListener("click", () => setRadioPlayerPref(!radioPrefs.radio_player));
  let rp = null; // { audio, ctx, analyser, gain, raf, buf }
  let lastStation = null;
  function radioWin(on) {
    const w = $("radio-win");
    if (!w) return;
    w.classList.toggle("hidden", !on);
    w.setAttribute("aria-hidden", on ? "false" : "true");
    if (on) {
      // pin to whole device pixels and keep inside the window (also after a resize/zoom change)
      const r = w.getBoundingClientRect();
      const x = snap(Math.max(0, Math.min(window.innerWidth - r.width, r.left)));
      const y = snap(Math.max(0, Math.min(window.innerHeight - r.height, r.top)));
      w.style.left = x + "px"; w.style.top = y + "px"; w.style.right = "auto";
    }
  }
  function stopRadio(close) {
    if (rp) {
      cancelAnimationFrame(rp.raf);
      try { rp.audio.pause(); } catch (_) { /* ignore */ }
      rp.audio.removeAttribute("src");
      try { rp.audio.load(); } catch (_) { /* ignore: drops the HTTP connection */ }
      try { rp.ctx.close(); } catch (_) { /* ignore */ }
      rp = null;
    }
    setState("STOPPAD", "");
    leds("radio-signal", 0);
    drawVu(-90);
    if (close) radioWin(false);
  }
  function leds(id, frac) {
    const el = $(id);
    if (!el) return;
    if (el.children.length !== 20) el.innerHTML = "<i></i>".repeat(20);
    const n = Math.round(Math.max(0, Math.min(1, frac)) * 20);
    [...el.children].forEach((c, i) => {
      c.className = i < n ? (i >= 18 ? "on pk" : i >= 14 ? "on hi" : "on") : "";
    });
  }
  function setState(txt, cls) {
    const st = $("radio-state");
    if (!st) return;
    st.textContent = txt;
    st.className = "rw-v rw-state" + (cls ? " " + cls : "");
  }
  function drawVu(db) {
    leds("radio-level", (db + 60) / 60);
    const t = $("radio-db"); if (t) t.textContent = db <= -89 ? "–" : db.toFixed(0) + " dB";
  }
  function tickRadio() {
    if (!rp) return;
    if (rp.analyser) {
      rp.analyser.getFloatTimeDomainData(rp.buf);
      let sum = 0;
      for (let i = 0; i < rp.buf.length; i++) sum += rp.buf[i] * rp.buf[i];
      const db = 20 * Math.log10(Math.sqrt(sum / rp.buf.length) + 1e-9);
      rp.db = rp.db == null ? db : Math.max(db, rp.db - 1.5); // fast attack, slow release
      drawVu(Math.max(-90, rp.db));
    }
    const a = rp.audio;
    let ahead = 0;
    try { if (a.buffered.length) ahead = a.buffered.end(a.buffered.length - 1) - a.currentTime; } catch (_) { /* ignore */ }
    const health = a.readyState >= 3 && !a.paused ? Math.min(1, 0.4 + ahead / 5) : a.readyState >= 2 ? 0.3 : 0.05;
    leds("radio-signal", health);
    if (!rp.analyser && a.readyState >= 3 && !a.paused && !rp.err) setState("SPELAR", "rx");
    else if (a.readyState >= 3 && !a.paused && !rp.err) {
      // MOTTAGNING while someone talks (level above the noise floor), TYST otherwise
      if (rp.db > -42) { rp.lastRx = performance.now(); }
      setState(performance.now() - (rp.lastRx || 0) < 600 ? "MOTTAGNING" : "TYST", performance.now() - (rp.lastRx || 0) < 600 ? "rx" : "");
    }
    rp.raf = requestAnimationFrame(tickRadio);
  }
  function radioErr(why, url) {
    const box = $("radio-err");
    if (!box) return;
    box.classList.toggle("hidden", !why);
    if (why) {
      $("radio-err-why").textContent = why;
      $("radio-err-link").href = url || "https://flygradiolive.se/";
    }
  }
  /* Plays the station's public stream straight from Flygradio Live (never proxied, stored or recorded).
     Root cause of "no stream plays" (2026-12-04): their Icecast server sends
     Access-Control-Allow-Origin twice ("*, *"). Chromium/WebView2 then blocks every CORS request
     from another origin, so <audio crossOrigin> (needed for the Web Audio level meter) and fetch()
     always fail; their own page works because it is same-origin. STV therefore checks CORS once per
     click and, when it is broken, plays the stream as a plain <audio> element (no CORS): sound works,
     but Chromium buffers the 8 kbit/s MP3 for roughly 30-40 s before the first sound and the NIVÅ
     meter is unavailable. The LYSSNA click is the user gesture, so autoplay is allowed. */
  async function corsOk(url) {
    const ac = new AbortController();
    const t = setTimeout(() => ac.abort(), 6000);
    try { const r = await fetch(url + (url.includes("?") ? "&" : "?") + "cors=" + Date.now(), { signal: ac.signal, cache: "no-store" }); ac.abort(); return r.ok; } catch (_) { return false; } finally { clearTimeout(t); }
  }
  async function playRadio(st) {
    stopRadio(false);
    radioWin(true);
    bringToFront($("radio-win"));  // LYSSNA: the receiver is always the top window
    radioErr("");
    try { $("radio-win").focus({ preventScroll: true }); } catch (_) { /* ignore */ }
    $("radio-name").textContent = st.name || "–";
    $("radio-freq").textContent = st.freq || "–––.–––";
    $("radio-icao").textContent = st.icao || "–";
    lastStation = st;
    setState("SÖKER STRÖM…", "");
    // create the audio context inside the click (user gesture) before any await
    let ctx = null;
    try { ctx = new (window.AudioContext || window.webkitAudioContext)(); } catch (_) { ctx = null; }
    let res;
    try {
      const q = new URLSearchParams({ icao: st.icao || "", freq: st.freq || "", key: st.key || "" });
      res = await (await fetch("/api/radio/resolve?" + q)).json();
    } catch (_) { res = { ok: false, error: "Kunde inte nå STV." }; }
    if (!res || !res.ok) {
      try { if (ctx) ctx.close(); } catch (_) { /* ignore */ }
      setState("STRÖM EJ TILLGÄNGLIG", "err");
      radioErr((res && res.error) || "Ingen ström.", "https://flygradiolive.se/");
      return;
    }
    $("radio-name").textContent = res.name || st.name || "–";
    $("radio-freq").textContent = res.freq || st.freq || "–––.–––";
    $("radio-src").href = res.source || "https://flygradiolive.se/";
    const vol = Number($("radio-volume").value) / 100;
    const cors = await corsOk(res.url);
    const t0 = performance.now();
    const audio = new Audio();
    if (cors) audio.crossOrigin = "anonymous";
    audio.preload = "auto";
    audio.volume = cors ? 1 : vol;
    rp = { audio, ctx: null, analyser: null, gain: null, raf: 0, buf: null, db: null, url: res.url, cors, t0 };
    const mine = rp;
    const ok = await new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (!done) { done = true; clearInterval(iv); resolve(v); } };
      audio.addEventListener("playing", () => finish(true), { once: true });
      audio.addEventListener("error", () => finish(false), { once: true });
      // the 8 kbit/s stream needs up to ~40 s of buffering before Chromium starts it
      const iv = setInterval(() => {
        if (rp !== mine) return finish(false);
        const s = Math.round((performance.now() - t0) / 1000);
        setState("ANSLUTEN — BUFFRAR " + s + " s", "");
        if (s >= 75) finish(false);
      }, 1000);
      audio.src = res.url + (res.url.includes("?") ? "&" : "?") + "v=" + Date.now();
      audio.play().catch(() => { /* the playing/error events decide */ });
    });
    if (rp !== mine) return;  // stopped or another station chosen meanwhile
    if (!ok) {
      try { audio.pause(); audio.removeAttribute("src"); audio.load(); } catch (_) { /* ignore */ }
      try { if (ctx) ctx.close(); } catch (_) { /* ignore */ }
      rp = null;
      setState("STRÖM EJ TILLGÄNGLIG", "err");
      radioErr("Stationen sänder inte just nu (inget ljud på 75 s) eller strömmen kunde inte spelas här.", res.source || "https://flygradiolive.se/");
      return;
    }
    if (cors && ctx) {
      try {
        const srcNode = ctx.createMediaElementSource(audio);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        const gain = ctx.createGain();
        gain.gain.value = vol;
        srcNode.connect(analyser); analyser.connect(gain); gain.connect(ctx.destination);
        if (ctx.state === "suspended") await ctx.resume();
        Object.assign(rp, { ctx, analyser, gain, buf: new Float32Array(analyser.fftSize) });
      } catch (_) { audio.volume = vol; }
    } else {
      try { if (ctx) ctx.close(); } catch (_) { /* ignore */ }
      const t = $("radio-db"); if (t) { t.textContent = "–"; t.title = "Nivåmätaren kräver CORS, som Flygradio Live-servern skickar felaktigt"; }
    }
    audio.addEventListener("waiting", () => { if (rp) setState("BUFFRAR…", ""); });
    audio.addEventListener("error", () => {
      if (!rp) return;
      rp.err = true;
      setState("STRÖM EJ TILLGÄNGLIG", "err");
      radioErr("Strömmen bröts.", res.source || "https://flygradiolive.se/");
    });
    setState("SPELAR", "rx");
    tickRadio();
  }
  if ($("radio-volume")) $("radio-volume").addEventListener("input", (e) => {
    if (!rp) return;
    const v = Number(e.target.value) / 100;
    if (rp.gain) rp.gain.gain.value = v; else rp.audio.volume = v;
  });
  if ($("radio-stop")) $("radio-stop").addEventListener("click", () => stopRadio(false));
  if ($("radio-play")) $("radio-play").addEventListener("click", () => { if (lastStation) playRadio(lastStation); });
  if ($("radio-win")) $("radio-win").addEventListener("keydown", (e) => {
    if (e.target && e.target.tagName === "INPUT" && e.key !== "Escape") return;
    const k = e.key.toLowerCase();
    if (k === "l") { e.preventDefault(); e.stopPropagation(); if (lastStation) playRadio(lastStation); }
    else if (k === "s") { e.preventDefault(); e.stopPropagation(); stopRadio(false); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); stopRadio(true); }
  });
  if ($("radio-win-close")) $("radio-win-close").addEventListener("click", () => stopRadio(true));
  window.addEventListener("pagehide", () => stopRadio(true));
  // If STV itself is shut down, stop the stream too (checked every 10 s while playing).
  setInterval(async () => {
    if (!rp) return;
    try { const r = await fetch("/api/health", { cache: "no-store" }); if (!r.ok) throw new Error(); } catch (_) { stopRadio(true); }
  }, 10000);
  (function dragRadioWin() {
    const head = $("radio-win-head"), w = $("radio-win");
    if (!head || !w) return;
    let sx = 0, sy = 0, ox = 0, oy = 0, on = false;
    head.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button")) return;
      on = true; sx = e.clientX; sy = e.clientY;
      const r = w.getBoundingClientRect(); ox = r.left; oy = r.top;
      head.setPointerCapture(e.pointerId);
    });
    head.addEventListener("pointermove", (e) => {
      if (!on) return;
      const x = snap(Math.max(0, Math.min(window.innerWidth - w.offsetWidth, ox + e.clientX - sx)));
      const y = snap(Math.max(0, Math.min(window.innerHeight - w.offsetHeight, oy + e.clientY - sy)));
      w.style.left = x + "px"; w.style.top = y + "px"; w.style.right = "auto";
    });
    head.addEventListener("pointerup", () => { on = false; });
  })();
  /* LYSSNA: in-app MOTTAGARE (default). Only a user who turned the player off in INSTÄLLNINGAR
     gets the website; an unplayable stream shows STRÖM EJ TILLGÄNGLIG with a link instead. */
  function listen(st) {
    if (radioPrefs.radio_player) playRadio(st);
    else window.open("https://flygradiolive.se/", "_blank", "noopener");
  }
  loadPrefs();

  /* ---- DEBUG ---- */
  async function openDebug() {
    const dlg = $("debug-dlg"), body = $("debug-body");
    show(dlg, true);
    try {
      let txt = await (await fetch("/api/debug.txt")).text();
      const sf = (window.STV && window.STV.statusFull) || {};
      const rows = Object.keys(sf).filter((k) => sf[k]).map((k) => "  " + k.replace(/^st-/, "").padEnd(8) + sf[k]);
      if (rows.length) txt += "\n\nBOTTENLISTEN (full text)\n" + rows.join("\n") + "\n";
      if (body) body.textContent = txt;
    } catch (err) {
      if (body) body.textContent = "Kunde inte hämta debuginfo: " + err;
    }
  }
  function toggleDebug() {
    const dlg = $("debug-dlg");
    if (dlg && !dlg.classList.contains("hidden")) show(dlg, false);
    else openDebug();
  }
  if ($("debug-copy")) $("debug-copy").addEventListener("click", () => copyText(($("debug-body") || {}).textContent || ""));

  /* ---- Daily report + archive ---- */
  let currentReportDay = null;
  async function openReport(day, { archive } = {}) {
    const dlg = $("rep-dlg"), body = $("rep-body"), arch = $("rep-archive");
    show(dlg, true);
    if (archive) {
      arch.classList.remove("hidden");
      try {
        const data = await (await fetch("/api/reports")).json();
        arch.innerHTML = (data.reports || []).map((r) =>
          `<button type="button" class="rep-row ${escapeHtml(r.level || "ok")}" data-day="${escapeHtml(r.day)}">${escapeHtml(r.day)} · ${escapeHtml(r.level_label || r.level)} · ${r.n_disturbances || 0} störningar</button>`
        ).join("") || "<p class='note'>Inga sparade rapporter.</p>";
        arch.querySelectorAll("[data-day]").forEach((b) => b.addEventListener("click", () => openReport(b.dataset.day)));
      } catch (err) {
        arch.textContent = "Kunde inte läsa arkivet: " + err;
      }
    } else if (arch) arch.classList.add("hidden");
    if (!day) return;
    currentReportDay = day;
    try {
      const meta = await (await fetch("/api/reports/" + day)).json();
      if (body) body.textContent = meta.summary || JSON.stringify(meta, null, 2);
      $("rep-title").textContent = "DYGNSRAPPORT " + day;
    } catch (err) {
      if (body) body.textContent = "Kunde inte läsa rapporten: " + err;
    }
  }
  function openArchive() { return openReport(null, { archive: true }); }
  if ($("rep-copy")) $("rep-copy").addEventListener("click", () => copyText(($("rep-body") || {}).textContent || ""));
  function downloadReport(ext) {
    if (!currentReportDay) return;
    const a = document.createElement("a");
    a.href = "/api/reports/" + currentReportDay + "/rapport-" + currentReportDay + "." + ext;
    a.download = "rapport-" + currentReportDay + "." + ext;
    a.click();
  }
  if ($("rep-txt")) $("rep-txt").addEventListener("click", () => downloadReport("txt"));
  if ($("rep-pdf")) $("rep-pdf").addEventListener("click", () => downloadReport("pdf"));

  async function checkDueReport() {
    try {
      const d = await (await fetch("/api/reports/due")).json();
      if (!d.exists && !d.report && !(d.pending || []).length) return;
      const day = (d.report && d.report.day) || d.day;
      if (!day || !d.exists && !d.report) return;
      const key = "stv.report.shown." + day;
      try { if (window.localStorage.getItem(key) === "1") return; } catch (_) { /* ignore */ }
      await openReport(day);
      try { window.localStorage.setItem(key, "1"); } catch (_) { /* ignore */ }
      beep("report");
    } catch (_) { /* ignore */ }
  }

  /* ---- Wizard ---- */
  function fieldInput(fid) {
    return `<label class="home-row"><span>${escapeHtml(fid.replace(/_/g, " ").toUpperCase())}</span><input type="password" data-wiz="${escapeHtml(fid)}" autocomplete="new-password" spellcheck="false" /></label>`;
  }
  async function openWizard(force) {
    const dlg = $("wiz-dlg"), body = $("wiz-body");
    show(dlg, true);
    try {
      const data = await (await fetch("/api/wizard" + (force ? "?force=1" : ""))).json();
      const f = data.facts || {};
      let html = "";
      html += "<h2>ADS-B</h2><ul>";
      (f.adsb || []).forEach((x) => {
        html += "<li><b>" + escapeHtml(x.label) + "</b> — " + escapeHtml(x.detail) +
          (x.url ? " " + extLink(x.url) : "") + "</li>";
      });
      html += "</ul><h2>AIS</h2>";
      (f.ais || []).forEach((x) => {
        html += "<section class='set-src" + (x.warning ? " wiz-warn" : "") + "'><div class='set-title'><b>" + escapeHtml(x.label) + "</b></div>";
        html += "<p>" + escapeHtml(x.detail) + (x.url ? " " + extLink(x.url) : "") + "</p>";
        (x.fields || []).forEach((fid) => { html += fieldInput(fid); });
        if (x.fields && x.fields.length) html += '<div class="set-btns"><button type="button" data-wiztest="' + escapeHtml(x.id) + '">TESTA</button><button type="button" class="primary" data-wizsave="' + escapeHtml(x.id) + '">SPARA</button></div><div class="set-res" data-wizres="' + escapeHtml(x.id) + '"></div>';
        html += "</section>";
      });
      if (f.station) {
        html += "<h2>" + escapeHtml(f.station.title) + "</h2><p>" + escapeHtml(f.station.body) + "</p><ul>";
        (f.station.links || []).forEach((l) => { html += "<li>" + extLink(l.url, l.label) + "</li>"; });
        html += "</ul>";
      }
      body.innerHTML = html;
      body.querySelectorAll("[data-wizsave],[data-wiztest]").forEach((b) => {
        b.addEventListener("click", () => wizKey(b));
      });
    } catch (err) {
      if (body) body.textContent = "Kunde inte hämta guiden: " + err;
    }
  }
  async function wizKey(btn) {
    const id = btn.dataset.wizsave || btn.dataset.wiztest;
    const test = !!btn.dataset.wiztest;
    const box = btn.closest(".set-src");
    const fields = {};
    box.querySelectorAll("[data-wiz]").forEach((inp) => { if (inp.value) fields[inp.dataset.wiz] = inp.value; });
    const resEl = box.querySelector("[data-wizres]");
    try {
      const url = test ? "/api/settings/test-key" : "/api/settings/keys";
      const r = await (await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ source: id, values: fields }) })).json();
      if (resEl) resEl.textContent = r.detail || r.error || (r.ok ? "OK" : "Fel");
    } catch (err) {
      if (resEl) resEl.textContent = String(err);
    }
  }
  if ($("wiz-skip")) $("wiz-skip").addEventListener("click", async () => {
    await fetch("/api/wizard/skip", { method: "POST" });
    show($("wiz-dlg"), false);
  });

  /* ---- Jammer estimate marker ---- */
  function ensureJamLayer() {
    const map = window.STV && window.STV.map;
    if (!map || map.getSource("jam")) return map;
    if (!styleReady(map, "jam", paintJammer)) return null;
    map.addSource("jam", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addLayer({
      id: "jam-fill", type: "fill", source: "jam",
      filter: ["==", ["get", "kind"], "ellipse"],
      paint: { "fill-color": "#ff8a3d", "fill-opacity": ["match", ["get", "hpd"], "50", 0.22, 0.08] },
    });
    map.addLayer({
      id: "jam-line", type: "line", source: "jam",
      filter: ["==", ["get", "kind"], "ellipse"],
      paint: { "line-color": "#ff8a3d", "line-width": ["match", ["get", "hpd"], "50", 2, 1], "line-dasharray": [2, 1] },
    });
    map.addLayer({
      id: "jam-pt", type: "circle", source: "jam",
      filter: ["==", ["get", "kind"], "peak"],
      paint: { "circle-color": "#ff8a3d", "circle-radius": 7, "circle-stroke-color": "#ffe0c0", "circle-stroke-width": 2 },
    });
    map.addLayer({
      id: "jam-label", type: "symbol", source: "jam",
      filter: ["==", ["get", "kind"], "peak"],
      layout: { "text-field": ["get", "label"], "text-size": 11, "text-offset": [0, 1.2], "text-anchor": "top", "text-font": ["Noto Sans Regular"] },
      paint: { "text-color": "#ffd8b0", "text-halo-color": "#070908", "text-halo-width": 1 },
    });
    return map;
  }
  function orientedEllipse(lat, lon, aKm, bKm, bearingDeg, hpd) {
    const kx = 111.320 * Math.max(0.2, Math.cos(lat * Math.PI / 180));
    const th = bearingDeg * Math.PI / 180;
    const ring = [];
    for (let i = 0; i <= 72; i++) {
      const t = (i / 72) * Math.PI * 2;
      const u = aKm * Math.cos(t), v = bKm * Math.sin(t);
      const east = u * Math.sin(th) + v * Math.cos(th);
      const north = u * Math.cos(th) - v * Math.sin(th);
      ring.push([lon + east / kx, lat + north / 110.574]);
    }
    return { type: "Feature", properties: { kind: "ellipse", hpd: String(hpd) }, geometry: { type: "Polygon", coordinates: [ring] } };
  }
  function ellipseFeat(lat, lon, km, hpd) {
    const dlat = km / 110.574, dlon = km / (111.320 * Math.max(0.2, Math.cos(lat * Math.PI / 180)));
    const ring = [];
    for (let i = 0; i <= 64; i++) {
      const a = (i / 64) * Math.PI * 2;
      ring.push([lon + dlon * Math.cos(a), lat + dlat * Math.sin(a)]);
    }
    return { type: "Feature", properties: { kind: "ellipse", hpd: String(hpd) }, geometry: { type: "Polygon", coordinates: [ring] } };
  }
  async function paintJammer() {
    const map = ensureJamLayer();
    if (!map) return;
    try {
      const hm = await (await fetch("/api/heatmap")).json();
      const m = hm.meta || {};
      const peak = m.peak || (m.peak_lat != null ? { lat: m.peak_lat, lon: m.peak_lon } : null);
      const feats = [];
      const el = m.ellipse;
      if (peak && peak.lat != null && el && el.a90_km) {
        feats.push(orientedEllipse(el.lat, el.lon, Math.max(0.5, el.a90_km), Math.max(0.5, el.b90_km), el.bearing_deg, 90));
        feats.push(orientedEllipse(el.lat, el.lon, Math.max(0.3, el.a50_km), Math.max(0.3, el.b50_km), el.bearing_deg, 50));
      } else if (peak && peak.lat != null) {
        const r50 = Math.sqrt((m.area_50_km2 || 0) / Math.PI) || 0;
        const r90 = Math.sqrt((m.area_90_km2 || 0) / Math.PI) || 0;
        if (r90) feats.push(ellipseFeat(peak.lat, peak.lon, r90, 90));
        if (r50) feats.push(ellipseFeat(peak.lat, peak.lon, r50, 50));
      }
      if (peak && peak.lat != null) {
        const axes = el && el.a90_km ? " · 90 %: " + el.a90_km.toFixed(0) + "×" + el.b90_km.toFixed(0) + " km, " + Math.round(el.bearing_deg) + "°" : "";
        const label = "STÖRSÄNDARE ≈ " + (m.peak_mgrs ? m.peak_mgrs + " · " : "") + peak.lat.toFixed(3) + " N " + peak.lon.toFixed(3) + " E" + axes;
        feats.push({ type: "Feature", properties: { kind: "peak", label }, geometry: { type: "Point", coordinates: [peak.lon, peak.lat] } });
      }
      if (map.getSource("jam")) map.getSource("jam").setData({ type: "FeatureCollection", features: feats });
    } catch (_) { /* ignore */ }
  }

  /* ---- Restrained C2-style tones (WebAudio, synthesized, no samples) ---- */
  const audio = { ctx: null, vol: 0.25, mute: false, muteEvent: {} };
  function acx() {
    if (!audio.ctx) audio.ctx = new (window.AudioContext || window.webkitAudioContext)();
    return audio.ctx;
  }
  function beep(kind) {
    if (audio.mute || audio.muteEvent[kind]) return;
    try {
      const ctx = acx();
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      const now = ctx.currentTime;
      const table = {
        p1: { f: 880, d: 0.12, n: 2 },
        p2: { f: 700, d: 0.10, n: 1 },
        spoof: { f: 520, d: 0.16, n: 2 },
        jammer: { f: 440, d: 0.22, n: 1 },
        sensor: { f: 330, d: 0.18, n: 1 },
        report: { f: 660, d: 0.15, n: 1 },
      };
      const spec = table[kind] || table.p2;
      o.type = "triangle";
      o.frequency.value = spec.f;
      g.gain.setValueAtTime(0, now);
      o.connect(g); g.connect(ctx.destination);
      for (let i = 0; i < spec.n; i++) {
        const t0 = now + i * (spec.d + 0.08);
        g.gain.linearRampToValueAtTime(audio.vol * 0.2, t0 + 0.01);
        g.gain.exponentialRampToValueAtTime(0.0001, t0 + spec.d);
      }
      o.start(now);
      o.stop(now + spec.n * (spec.d + 0.1) + 0.05);
    } catch (_) { /* Autoplay may be blocked until a click. */ }
  }


  /* ---- OSINT / cases / quality ---- */
  function tipRow(t) {
    const cls = t.correlated ? "osint-tip correlated" : "osint-tip";
    const link = t.url ? " " + extLink(t.url, "KÄLLA") : "";
    const rel = (t.related_alerts && t.related_alerts.length) ? " · korrelerad med " + t.related_alerts.length + " larm" : "";
    return '<article class="' + cls + '"><h3>' + escapeHtml(t.title || t.kind || "Tips") + "</h3><p>" +
      escapeHtml(t.summary || "") + link + "</p><p class='note'>" + escapeHtml((t.disclaimer || "Tips, inte faktum.") + " · " + (t.source || "") + rel) + "</p></article>";
  }
  async function openOsint() {
    const dlg = $("osint-dlg"), body = $("osint-body");
    show(dlg, true);
    try {
      const data = await (await fetch("/api/osint")).json();
      const tips = data.tips || [];
      body.innerHTML = (data.disclaimer ? "<p class='set-note'>" + escapeHtml(data.disclaimer) + "</p>" : "") +
        (tips.map(tipRow).join("") || "<p class='note'>Inga tips just nu.</p>");
    } catch (err) {
      if (body) body.textContent = "Kunde inte hämta OSINT: " + err;
    }
  }
  function toggleOsint() {
    const dlg = $("osint-dlg");
    if (dlg && !dlg.classList.contains("hidden")) show(dlg, false);
    else openOsint();
  }
  let currentCaseId = null;
  async function openCases() {
    const dlg = $("cases-dlg"), body = $("cases-body"), det = $("cases-detail");
    show(dlg, true);
    if (det) det.classList.add("hidden");
    try {
      const data = await (await fetch("/api/cases?rebuild=1")).json();
      const rows = data.cases || [];
      body.innerHTML = rows.map((c) =>
        '<button type="button" class="rep-row ' + escapeHtml(c.level || "ok") + '" data-cid="' + c.id + '">' +
        escapeHtml((c.start_ts || "").slice(0, 16).replace("T", " ") + " · " + (c.level || "") + " · " + (c.summary || "").slice(0, 120)) +
        "</button>"
      ).join("") || "<p class='note'>Inga fall i arkivet ännu.</p>";
      body.querySelectorAll("[data-cid]").forEach((b) => b.addEventListener("click", async () => {
        currentCaseId = b.dataset.cid;
        const txt = await (await fetch("/api/cases/" + currentCaseId + ".txt")).text();
        if (det) { det.textContent = txt; det.classList.remove("hidden"); }
      }));
    } catch (err) {
      if (body) body.textContent = "Kunde inte läsa fallen: " + err;
    }
  }
  function toggleCases() {
    const dlg = $("cases-dlg");
    if (dlg && !dlg.classList.contains("hidden")) show(dlg, false);
    else openCases();
  }
  if ($("cases-export")) $("cases-export").addEventListener("click", async () => {
    if (!currentCaseId) return;
    const txt = await (await fetch("/api/cases/" + currentCaseId + ".txt")).text();
    const blob = new Blob([txt], { type: "text/plain" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "fall-" + currentCaseId + ".txt";
    a.click();
  });
  function methodCard(name, block) {
    if (!block) return "<article class='osint-tip'><h3>" + escapeHtml(name) + "</h3><p>Ingen skattning.</p></article>";
    const lat = block.lat != null ? block.lat : (block.peak && block.peak.lat);
    const lon = block.lon != null ? block.lon : (block.peak && block.peak.lon);
    const extra = block.note || block.count != null && ("räkning " + (block.peak && block.peak.count) + ", avvikelse " + (block.peak && block.peak.vs_mean)) || "";
    const pos = (lat != null) ? (Number(lat).toFixed(3) + "° N  " + Number(lon).toFixed(3) + "° E") : "—";
    return "<article class='osint-tip'><h3>" + escapeHtml(name) + "</h3><p>" + escapeHtml(pos) + "</p><p class='note'>" + escapeHtml(String(extra || "")) + "</p></article>";
  }
  async function openQuality() {
    const dlg = $("qual-dlg"), body = $("qual-body"), warn = $("qual-warn");
    show(dlg, true);
    try {
      const data = await (await fetch("/api/quality")).json();
      const q = data.quality || {};
      if (warn) {
        warn.textContent = (q.note || "") + (q.warnings && q.warnings.length ? " " + q.warnings.join(" ") : "");
        warn.classList.toggle("hidden", !warn.textContent);
      }
      const methods = [
        ["Radiohorisont", data.horizon],
        ["Signalstyrka (minsta kvadrat)", data.nls],
        ["Parvisa horisontskärningar", data.pairwise],
      ];
      body.innerHTML = (q.show_methods_side_by_side ? "<p class='set-note'>Metoder visas sida vid sida (underlaget är tunt).</p>" : "") +
        methods.map(([n, b]) => methodCard(n, b)).join("") + "<div id='rinex-box' class='osint-tip'><h3>GNSS-REFERENSSTATIONER (EUREF/IGS)</h3><p>Hämtar …</p></div>";
      paintRinex(false);
    } catch (err) {
      if (body) body.textContent = "Kunde inte hämta lokalisering: " + err;
    }
  }
  const rinexSort = { key: "region", dir: 1 };
  let rinexPoll = null;
  function rinexGps(st) {
    const b = (st.bands || []).find((x) => x.constellation === "GPS" && x.band === "L1");
    return b ? b.snr_mean : null;
  }
  async function paintRinex(refresh) {
    const box = $("rinex-box");
    if (!box) return;
    try {
      const d = await (await fetch("/api/rinex/assess" + (refresh ? "?refresh=1" : ""))).json();
      const running = d.update && d.update.running;
      const val = (st, k) => (k === "gps" ? (rinexGps(st) ?? -1) : k === "dist_km" ? st.dist_km : k === "status" ? st.status : k === "id" ? st.id : (st.region || st.country || ""));
      const rows = (d.stations || []).slice().sort((a, b) => {
        const va = val(a, rinexSort.key), vb = val(b, rinexSort.key);
        const c = typeof va === "number" ? va - vb : String(va).localeCompare(String(vb), "sv");
        return (c || a.id.localeCompare(b.id)) * rinexSort.dir;
      });
      const regs = Object.entries(d.regions || {}).map(([r, g]) => escapeHtml(r) + " " + g.data + "/" + g.n + (g.anomaly ? ' <span class="rx-bad">' + g.anomaly + " avvikelse</span>" : "")).join(" · ");
      const th = (k, t) => "<th data-rsort='" + k + "' class='sortable'>" + t + (rinexSort.key === k ? (rinexSort.dir > 0 ? " ▲" : " ▼") : "") + "</th>";
      let html = "<h3>GNSS-REFERENSSTATIONER (EUREF/IGS) – NORDEN OCH ÖSTERSJÖN</h3><p>" + escapeHtml(d.assessment || "") + "</p>" +
        "<p class='note'>Per land (med data/totalt): " + regs + "</p>" +
        "<table class='rinex-tab'><tr>" + th("region", "LAND") + th("id", "STATION") + th("status", "STATUS") + th("gps", "GPS L1") + "<th>SNR PER BAND (dB-Hz, Z)</th><th>SENAST</th>" + th("dist_km", "AVST.") + "</tr>";
      let lastRegion = null;
      rows.forEach((st) => {
        const region = st.region || st.country || "";
        if (rinexSort.key === "region" && region !== lastRegion) { html += "<tr class='rinex-grp'><td colspan='7'>" + escapeHtml(region.toUpperCase()) + "</td></tr>"; lastRegion = region; }
        const bands = (st.bands || []).filter((b) => ["GPS", "Galileo", "GLONASS", "BeiDou"].includes(b.constellation))
          .map((b) => '<span class="' + (b.anomaly ? "rx-bad" : "") + '">' + escapeHtml(b.constellation.slice(0, 3).toUpperCase() + " " + b.band + " " + b.snr_mean + (b.z != null ? " (" + b.z + ")" : "")) + "</span>").join(" · ");
        const g = rinexGps(st);
        html += "<tr><td>" + escapeHtml(st.country || "") + "</td><td>" + escapeHtml(st.id + (st.name && st.name !== st.id ? " " + st.name : "")) + "</td><td class='" + (st.status === "AVVIKELSE" ? "rx-bad" : "") + "'>" + escapeHtml(st.status) + "</td><td>" + (g == null ? "–" : escapeHtml(String(g))) + "</td><td>" + (bands || "–") + "</td><td>" + escapeHtml((st.ts || "–").slice(11, 16)) + "</td><td>" + escapeHtml(String(st.dist_km)) + " km</td></tr>";
      });
      html += "</table><p class='note'>" + escapeHtml(d.note || "") + "</p><div class='set-btns'><button type='button' id='rinex-refresh'" + (running ? " disabled" : "") + ">" + (running ? "HÄMTAR … (en fil i taget)" : "HÄMTA SENASTE TIMMEN") + "</button> <button type='button' id='rinex-layer'>" + (rinexOn ? "DÖLJ PÅ KARTAN" : "VISA PÅ KARTAN") + " <kbd>Shift+S</kbd></button></div>";
      box.innerHTML = html;
      box.querySelectorAll("th[data-rsort]").forEach((h) => h.addEventListener("click", () => {
        const k = h.dataset.rsort;
        rinexSort.dir = rinexSort.key === k ? -rinexSort.dir : 1;
        rinexSort.key = k;
        paintRinex(false);
      }));
      const b = $("rinex-refresh");
      if (b) b.addEventListener("click", () => paintRinex(true));
      const lb = $("rinex-layer");
      if (lb) lb.addEventListener("click", () => { toggleRinexLayer(); paintRinex(false); });
      clearTimeout(rinexPoll);
      if (running) rinexPoll = setTimeout(() => { if ($("rinex-box")) paintRinex(false); }, 5000);
      else if (rinexOn) paintRinexLayer();
    } catch (err) {
      box.innerHTML = "<h3>GNSS-REFERENSSTATIONER</h3><p>Kunde inte hämta: " + escapeHtml(String(err)) + "</p>";
    }
  }
  /* ---- X4 map layer: reference stations over the whole area (Shift+S) ---- */
  let rinexOn = false;
  let rinexWaiting = false;
  function ensureRinexLayer() {
    const map = window.STV && window.STV.map;
    if (!map || map.getSource("rinex")) return map;
    if (!map.isStyleLoaded()) {
      // The style may still be loading (start-up or a basemap switch): retry when the map is idle.
      if (!rinexWaiting) {
        rinexWaiting = true;
        map.once("idle", () => { rinexWaiting = false; if (ensureRinexLayer() && rinexOn) paintRinexLayer(); });
      }
      return null;
    }
    map.addSource("rinex", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addLayer({
      id: "rinex-pt", type: "circle", source: "rinex", layout: { visibility: rinexOn ? "visible" : "none" },
      paint: {
        "circle-radius": 5,
        "circle-color": ["match", ["get", "status"], "AVVIKELSE", "#ff5a6e", "normal", "#3dffc8", "#5b6b63"],
        "circle-stroke-color": "#0b0f0d", "circle-stroke-width": 1.5,
      },
    });
    map.addLayer({
      id: "rinex-label", type: "symbol", source: "rinex", layout: {
        visibility: rinexOn ? "visible" : "none", "text-field": ["get", "id"], "text-size": 10, "text-offset": [0, 1.1],
        "text-font": ["Noto Sans Regular"],
      },
      paint: { "text-color": "#9fd8c4", "text-halo-color": "#000", "text-halo-width": 1 },
    });
    return map;
  }
  async function paintRinexLayer() {
    const map = ensureRinexLayer();
    if (!map || !rinexOn) return;
    try {
      const d = await (await fetch("/api/rinex/stations")).json();
      if (map.getSource("rinex")) map.getSource("rinex").setData(d);
      const n = (d.features || []).length;
      const bad = (d.features || []).filter((f) => f.properties.status === "AVVIKELSE").length;
      toast40("REFERENSSTATIONER: " + n + " i Norden och Östersjön" + (bad ? ", " + bad + " med SNR-fall" : ""));
    } catch (_) { /* ignore */ }
  }
  function toggleRinexLayer() {
    const map = ensureRinexLayer();
    rinexOn = !rinexOn;
    if (map) ["rinex-pt", "rinex-label"].forEach((id) => { if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", rinexOn ? "visible" : "none"); });
    try { window.localStorage.setItem("stv.rinex", rinexOn ? "1" : "0"); } catch (_) { /* ignore */ }
    if (rinexOn) paintRinexLayer();
    repaintControls();
  }
  function toggleQuality() {
    const dlg = $("qual-dlg");
    if (dlg && !dlg.classList.contains("hidden")) show(dlg, false);
    else openQuality();
  }
  async function paintQualityBanner() {
    const el = $("geo-quality");
    if (!el) return;
    try {
      const data = await (await fetch("/api/quality")).json();
      const q = data.quality || {};
      if (q.show_banner) { // only during an active localization/jamming event with thin geometry
        el.textContent = q.note + (q.warnings && q.warnings[0] ? " " + q.warnings[0] : "");
        el.classList.remove("hidden");
      } else {
        el.classList.add("hidden");
      }
    } catch (_) { /* ignore */ }
  }

  /* ---- X1 pairwise intersections layer (Ä) ---- */
  let pwOn = false;
  function ensurePwLayer() {
    const map = window.STV && window.STV.map;
    if (!map || map.getSource("pw")) return map;
    if (!styleReady(map, "pw", paintPairwise)) return null;
    map.addSource("pw", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addLayer({
      id: "pw-fill", type: "fill", source: "pw",
      layout: { visibility: "none" },
      paint: {
        "fill-color": ["interpolate", ["linear"], ["get", "z"], 0, "#2a6f8f", 1.5, "#d6b23a", 3, "#ff5a3d"],
        "fill-opacity": ["interpolate", ["linear"], ["get", "z"], -1, 0.05, 0, 0.18, 3, 0.55],
      },
    });
    map.addLayer({
      id: "pw-line", type: "line", source: "pw", layout: { visibility: "none" },
      paint: { "line-color": "#d6b23a", "line-width": 0.6, "line-opacity": 0.6 },
    });
    map.addLayer({
      id: "pw-label", type: "symbol", source: "pw", layout: {
        visibility: "none", "text-field": ["to-string", ["get", "count"]], "text-size": 10, "text-font": ["Noto Sans Regular"],
      },
      paint: { "text-color": "#e8f0ea", "text-halo-color": "#000", "text-halo-width": 1 },
    });
    return map;
  }
  async function paintPairwise() {
    const map = ensurePwLayer();
    if (!map || !pwOn) return;
    try {
      const d = await (await fetch("/api/pairwise")).json();
      if (map.getSource("pw")) map.getSource("pw").setData({ type: "FeatureCollection", features: d.features || [] });
      const m = d.meta || {};
      const n = (d.features || []).length;
      toast40(n ? ("SKÄRNINGAR: " + (m.n_intersections || 0) + " skärningar i " + n + " rutor (vinkel " + (m.angle_range || [25, 165]).join("–") + "°)") : ("SKÄRNINGAR: inga skärningar just nu (" + (m.n_samples || 0) + " horisontpassager, " + (m.n_pairs || 0) + " par) — lagret fylls när störda flygplan passerar horisonten"));
    } catch (_) { /* ignore */ }
  }
  function togglePairwise() {
    const map = ensurePwLayer();
    pwOn = !pwOn;
    if (map) ["pw-fill", "pw-line", "pw-label"].forEach((id) => { if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", pwOn ? "visible" : "none"); });
    try { window.localStorage.setItem("stv.pw", pwOn ? "1" : "0"); } catch (_) { /* ignore */ }
    if (pwOn) paintPairwise();
    repaintControls();
  }
  function toast40(msg) {
    let el = document.getElementById("toast40");
    if (!el) { el = document.createElement("div"); el.id = "toast40"; el.className = "toast40"; document.body.appendChild(el); }
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toast40.t);
    toast40.t = setTimeout(() => el.classList.remove("show"), 3500);
  }

  /* ---- sound on/off (Ö) ---- */
  function setSound(on) {
    audio.mute = !on;
    try { window.localStorage.setItem("stv.mute", on ? "0" : "1"); } catch (_) { /* ignore */ }
    const lbl = document.getElementById("ctl-sound-label");
    if (lbl) lbl.textContent = on ? "LJUD PÅ" : "LJUD AV";
    repaintControls();
  }
  function toggleSound() { setSound(audio.mute); if (!audio.mute) beep("ok"); toast40(audio.mute ? "Ljud av" : "Ljud på"); }

  /* ---- REGLAGE → KÄLLOR feed toggles ---- */
  const feeds = {};
  async function loadFeeds() {
    try {
      const d = await (await fetch("/api/feeds")).json();
      (d.feeds || []).forEach((f) => { feeds[f.id] = f.on; });
      repaintControls();
    } catch (_) { /* ignore */ }
  }
  async function toggleFeed(id) {
    const want = !(feeds[id] !== false);
    const before = feeds[id];
    feeds[id] = want; // show the new state at once; the server answer confirms it
    repaintControls();
    try {
      const r = await fetch("/api/feeds/" + encodeURIComponent(id), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: want }) });
      const d = await r.json();
      (d.feeds || []).forEach((f) => { feeds[f.id] = f.on; });
      const f = (d.feeds || []).find((x) => x.id === id);
      toast40((f ? f.label : id) + (want ? " startad" : " pausad"));
    } catch (err) { feeds[id] = before; toast40("Kunde inte ändra källan: " + err); }
    repaintControls();
  }
  function dlgOpen(id) { const d = $(id); return !!d && !d.classList.contains("hidden"); }
  /* Single source of truth for every toggle button: REGLAGE paints aria-pressed + .on/.active from
     this on every tick, so the lit state follows clicks, shortcuts, saved settings and other code. */
  function pressed(id) {
    if (id === "atc") return atcOn;
    if (id === "debug") return dlgOpen("debug-dlg");
    if (id === "osint") return dlgOpen("osint-dlg");
    if (id === "cases") return dlgOpen("cases-dlg");
    if (id === "quality") return dlgOpen("qual-dlg");
    if (id === "daily-report") return drOpen();
    if (id === "wizard") return dlgOpen("wiz-dlg");
    if (id === "layer-pairwise") return pwOn;
    if (id === "layer-rinex") return rinexOn;
    if (id === "layer-radio") return radioOn;
    if (id === "radio-player") return !!radioPrefs.radio_player;
    if (id === "sound") return !audio.mute;
    if (id.startsWith("feed-")) return feeds[id.slice(5)] !== false;
    return undefined;
  }
  function repaintControls() {
    document.querySelectorAll("#reglage button[data-act], .stv-toggle[data-act]").forEach((btn) => {
      const v = pressed(btn.dataset.act);
      if (v === undefined) return;
      btn.setAttribute("aria-pressed", String(!!v));
      btn.classList.toggle("on", !!v);
      btn.classList.toggle("active", !!v);
    });
  }

  /* ---- boot ---- */
  function boot() {
    try { if (window.localStorage.getItem("stv.mute") === "1") setSound(false); } catch (_) { /* ignore */ }
    loadFeeds();
    setInterval(loadFeeds, 30000);
    setInterval(paintPairwise, 60000);
    try { if (window.localStorage.getItem("stv.pw") === "1") togglePairwise(); } catch (_) { /* ignore */ }
    hookMapClicks();
    paintRadioLayer();  // airports are part of the base map, always drawn at start
    try { if (window.localStorage.getItem("stv.atc") === "1") setAtcVisible(true); } catch (_) { /* ignore */ }
    paintJammer();
    paintQualityBanner();
    let noAuto = false;  // automated UI tests: no automatic popups (report / first-run guide)
    try { noAuto = window.localStorage.getItem("stv.test.noauto") === "1"; } catch (_) { /* ignore */ }
    if (!noAuto) {
      checkDueReport();
      fetch("/api/wizard").then((r) => r.json()).then((d) => { if (d.needed) openWizard(false); }).catch(() => {});
    }
    setInterval(tickCards, 500);
    setInterval(paintJammer, 30000);
    if (!noAuto) setInterval(checkDueReport, 60000);
  }
  if (window.STV && window.STV.map) boot();
  else window.addEventListener("stv:ready", boot, { once: true });


  /* ---- DYGNSRAPPORT (Shift+D): own draggable window, browse days and areas ---- */
  const dr = { days: [], idx: -1, meta: null, cells: null, area: "" };
  function drWin() { return $("dr-win"); }
  function drOpen() { const w = drWin(); return !!w && !w.classList.contains("hidden"); }
  function drPlace() {
    const w = drWin();
    if (!w || w.dataset.placed) return;
    const r = w.getBoundingClientRect();
    w.style.left = snap(Math.max(8, (window.innerWidth - r.width) / 2)) + "px";
    w.style.top = snap(Math.max(8, Math.min(72, window.innerHeight - r.height - 44))) + "px";
    w.dataset.placed = "1";
  }
  function drKeepInside() {
    const w = drWin();
    if (!w || !drOpen()) return;
    const r = w.getBoundingClientRect();
    w.style.left = snap(Math.max(0, Math.min(window.innerWidth - r.width, r.left))) + "px";
    w.style.top = snap(Math.max(0, Math.min(window.innerHeight - r.height, r.top))) + "px";
  }
  window.addEventListener("resize", drKeepInside);
  function fmtPct(v) { return v == null ? "–" : Math.round(Number(v)) + " %"; }
  function drSetNav() {
    const has = dr.days.length > 0;
    $("dr-prev").disabled = !has || dr.idx >= dr.days.length - 1;
    $("dr-next").disabled = !has || dr.idx <= 0;
    $("dr-day").disabled = !has;
    ["dr-copy", "dr-txt", "dr-pdf"].forEach((id) => { $(id).disabled = !has || !dr.meta; });
  }
  function drRender() {
    const box = $("dr-content");
    const title = $("dr-title");
    const areaRow = $("dr-area-row");
    if (!dr.days.length) {
      title.textContent = "DYGNSRAPPORT";
      areaRow.classList.add("hidden");
      box.innerHTML = "<div class='dr-empty'><b>INGEN DYGNSRAPPORT ÄNNU</b><p>Rapporten skapas varje dag kl. 21:00 UTC (22:00 svensk normaltid) och täcker de senaste 24 timmarna för hela området, per område. Låt STV vara igång över en rapporttid så visas den här.</p><p>Äldre rapporter hittar du sedan med ◀ FÖREGÅENDE / NÄSTA ▶ eller piltangenterna.</p></div>";
      drSetNav();
      return;
    }
    const m = dr.meta;
    const day = dr.days[dr.idx].day;
    title.textContent = "DYGNSRAPPORT · " + day;
    if (!m) { box.innerHTML = "<div class='dr-empty'>Hämtar …</div>"; drSetNav(); return; }
    if (m.error) { box.innerHTML = "<div class='dr-empty'>Kunde inte läsa rapporten: " + escapeHtml(m.error) + "</div>"; drSetNav(); return; }
    const regions = m.regions || [];
    const sel = $("dr-area");
    if (regions.length > 1) {
      areaRow.classList.remove("hidden");
      sel.innerHTML = "<option value=''>HELA OMRÅDET (" + regions.length + " områden)</option>" +
        regions.map((g) => "<option value='" + escapeHtml(g.region) + "'>" + escapeHtml(g.region) + "</option>").join("");
      if (!regions.some((g) => g.region === dr.area)) dr.area = "";
      sel.value = dr.area;
    } else { areaRow.classList.add("hidden"); dr.area = ""; }
    const lvl = String(m.alarm_level || (dr.days[dr.idx].level) || "ok");
    const info = dr.days[dr.idx];
    const pick = dr.area ? regions.find((g) => g.region === dr.area) : null;
    let html = "<div class='dr-level " + escapeHtml(lvl) + "'><span class='dr-badge'>" + escapeHtml(info.level_label || lvl) + "</span>" +
      "<span class='dr-win-note'>" + escapeHtml(m.window && m.window.start ? String(m.window.start).slice(0, 16).replace("T", " ") + " – " + String(m.window.end || "").slice(0, 16).replace("T", " ") + " UTC" : "21:00–21:00 UTC") + "</span></div>";
    const kpi = pick
      ? [["RÖDA CELLER", pick.n_red], ["GULA CELLER", pick.n_yellow], ["MAX ANDEL STÖRDA", fmtPct(pick.max_pct_bad)], ["ANDEL AV RÖDA", m.n_red_cells ? fmtPct(100 * pick.n_red / m.n_red_cells) : "–"]]
      : [["RÖDA CELLER", m.n_red_cells], ["GULA CELLER", m.n_yellow_cells], ["STÖRDA LUFTFARTYG", m.n_degraded_aircraft], ["SPOOFING", m.n_spoof_events]];
    html += "<div class='dr-kpi'>" + kpi.map(([k, v]) => "<div><span>" + k + "</span><b>" + escapeHtml(String(v == null ? "–" : v)) + "</b></div>").join("") + "</div>";
    if (regions.length) {
      const rows = (pick ? [pick] : regions).map((g) =>
        "<tr data-area='" + escapeHtml(g.region) + "' class='" + (g.n_red ? "red" : g.n_yellow ? "yellow" : "") + "'><td>" + escapeHtml(g.region) +
        "</td><td>" + g.n_red + "</td><td>" + g.n_yellow + "</td><td>" + fmtPct(g.max_pct_bad) + "</td></tr>").join("");
      html += "<h3>PER OMRÅDE</h3><table class='dr-table'><thead><tr><th>OMRÅDE</th><th>RÖDA</th><th>GULA</th><th>MAX</th></tr></thead><tbody>" + rows + "</tbody></table>";
    } else {
      html += "<p class='dr-note'>Fördelning per område finns i rapporter från v0.4.0 och senare.</p>";
    }
    if (pick) {
      const cells = (dr.cells || []).filter((c) => c.region === pick.region);
      html += "<h3>CELLER I " + escapeHtml(pick.region.toUpperCase()) + "</h3>" + (cells.length
        ? "<table class='dr-table'><thead><tr><th>H3-CELL</th><th>NIVÅ</th><th>MAX</th><th>TID (UTC)</th></tr></thead><tbody>" +
          cells.slice(0, 40).map((c) => "<tr class='" + (c.n_red ? "red" : "yellow") + "'><td class='mono'>" + escapeHtml(c.h3_cell || "") + "</td><td>" + (c.n_red ? "RÖD" : "GUL") +
            "</td><td>" + fmtPct(c.max_pct_bad) + "</td><td>" + escapeHtml(String(c.first || "").slice(11, 16)) + "–" + escapeHtml(String(c.last || "").slice(11, 16)) + "</td></tr>").join("") + "</tbody></table>"
        : "<p class='dr-note'>Cellista per område finns i rapporter som skapats av v0.4.0.</p>");
    }
    html += "<h3>SAMMANFATTNING</h3><pre class='dr-sum'>" + escapeHtml(m.summary || "") + "</pre>";
    box.innerHTML = html;
    box.querySelectorAll("tr[data-area]").forEach((tr) => tr.addEventListener("click", () => { dr.area = dr.area === tr.dataset.area ? "" : tr.dataset.area; drRender(); }));
    drSetNav();
    drKeepInside();
  }
  async function drLoad(idx) {
    if (!dr.days.length) { dr.idx = -1; drRender(); return; }
    dr.idx = Math.max(0, Math.min(dr.days.length - 1, idx));
    $("dr-day").value = dr.days[dr.idx].day;
    dr.meta = null; dr.cells = null;
    drRender();
    const day = dr.days[dr.idx].day;
    try {
      const r = await fetch("/api/reports/" + day);
      const m = await r.json();
      if (!r.ok) throw new Error(m.error || r.status);
      if (dr.days[dr.idx].day !== day) return;
      dr.meta = m;
      const gj = m.files && m.files.geojson;
      if (gj) {
        try {
          const g = await (await fetch("/api/reports/" + day + "/" + gj)).json();
          dr.cells = (g.features || []).filter((f) => f.properties && f.properties.typ === "störning" && f.properties.region).map((f) => f.properties)
            .sort((a, b) => (b.n_red - a.n_red) || (b.max_pct_bad - a.max_pct_bad));
        } catch (_) { dr.cells = []; }
      }
    } catch (err) { dr.meta = { error: String(err.message || err) }; }
    drRender();
  }
  async function openDaily(day) {
    const w = drWin();
    if (!w) return;
    show(w, true);
    if ($("dr-btn")) $("dr-btn").setAttribute("aria-expanded", "true");
    drPlace();
    try { w.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
    try {
      const d = await (await fetch("/api/reports")).json();
      dr.days = d.reports || [];
    } catch (_) { dr.days = []; }
    $("dr-day").innerHTML = dr.days.length ? "" : "<option value=''>INGA RAPPORTER</option>";
    $("dr-day").innerHTML += dr.days.map((r) => "<option value='" + escapeHtml(r.day) + "'>" + escapeHtml(r.day) + " · " + escapeHtml(String(r.level || "ok").toUpperCase()) + "</option>").join("");
    const i = day ? dr.days.findIndex((r) => r.day === day) : 0;
    await drLoad(i < 0 ? 0 : i);
    drKeepInside();
  }
  function closeDaily() {
    show(drWin(), false);
    if ($("dr-btn")) { $("dr-btn").setAttribute("aria-expanded", "false"); }
  }
  function toggleDaily() { if (drOpen()) closeDaily(); else openDaily(); }
  if (drWin()) {
    $("dr-btn") && $("dr-btn").addEventListener("click", toggleDaily);
    $("dr-close").addEventListener("click", closeDaily);
    $("dr-prev").addEventListener("click", () => drLoad(dr.idx + 1));
    $("dr-next").addEventListener("click", () => drLoad(dr.idx - 1));
    $("dr-day").addEventListener("change", (e) => drLoad(dr.days.findIndex((r) => r.day === e.target.value)));
    $("dr-area").addEventListener("change", (e) => { dr.area = e.target.value; drRender(); });
    $("dr-copy").addEventListener("click", () => copyText((dr.meta && dr.meta.summary) || ""));
    const dl = (ext) => { if (!dr.days.length) return; const day = dr.days[dr.idx].day; const a = document.createElement("a"); a.href = "/api/reports/" + day + "/rapport-" + day + "." + ext; a.download = "rapport-" + day + "." + ext; a.click(); };
    $("dr-txt").addEventListener("click", () => dl("txt"));
    $("dr-pdf").addEventListener("click", () => dl("pdf"));
    drWin().addEventListener("keydown", (e) => {
      const tag = e.target && e.target.tagName;
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeDaily(); return; }
      if (tag === "SELECT" || tag === "INPUT") return;
      if (e.key === "ArrowLeft") { e.preventDefault(); e.stopPropagation(); drLoad(dr.idx + 1); }
      else if (e.key === "ArrowRight") { e.preventDefault(); e.stopPropagation(); drLoad(dr.idx - 1); }
      else if (e.key === "ArrowUp" || e.key === "ArrowDown" || e.key === "PageUp" || e.key === "PageDown") e.stopPropagation();
    });
    (function dragDaily() {
      const head = $("dr-head"), w = drWin();
      let sx = 0, sy = 0, ox = 0, oy = 0, on = false;
      head.addEventListener("pointerdown", (e) => {
        if (e.target.closest("button")) return;
        on = true; sx = e.clientX; sy = e.clientY;
        const r = w.getBoundingClientRect(); ox = r.left; oy = r.top;
        head.setPointerCapture(e.pointerId);
      });
      head.addEventListener("pointermove", (e) => {
        if (!on) return;
        w.style.left = snap(Math.max(0, Math.min(window.innerWidth - w.offsetWidth, ox + e.clientX - sx))) + "px";
        w.style.top = snap(Math.max(0, Math.min(window.innerHeight - w.offsetHeight, oy + e.clientY - sy))) + "px";
      });
      head.addEventListener("pointerup", () => { on = false; });
    })();
  }
  window.STV40 = {
    bringToFront, closeAllCards, openCard, toggleAtc, openDaily, closeDaily, toggleDaily, setAtcVisible, atcOn: () => atcOn,
    toggleDebug, openDebug, openReport, openArchive, openWizard, beep,
    toggleOsint, openOsint, toggleCases, openCases, toggleQuality, openQuality,
    togglePairwise, toggleRinexLayer, toggleRadioLayer, isRadioOn: () => radioOn, setPhotosPref, paintPhoto, radioPrefs: () => ({ ...radioPrefs }), radioState: () => (rp ? { url: rp.url, cors: !!rp.cors, time: rp.audio ? rp.audio.currentTime : 0, playing: !!rp.audio && !rp.audio.paused && rp.audio.readyState >= 2 } : null), openRadioBox, playRadio, stopRadio, setRadioPlayerPref, loadPrefs, toggleSound, setSound, toggleFeed, loadFeeds, pressed, repaintControls,
    CLOSE_ALL: CLOSE_ALL(),
  };
})();

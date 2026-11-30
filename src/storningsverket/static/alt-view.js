/* Alternate "rutnät" view for Störningsverket – Pejl m/26.
 *
 * Rectangular GNSS-grid view (GPSJAM-like share of degraded aircraft per cell:
 * unique aircraft, levels <2% / 2–10% / >10%) rather than the C2 view's H3
 * hexes + GPSJAM n_bad-1 formula. Aircraft are drawn as heading-aware SVG
 * silhouettes on dark-filtered OSM raster tiles.
 *
 * Leaflet is BSD-2-Clause. Map tiles © OpenStreetMap contributors.
 * Data: storningsverket's own /api/aircraft, /api/status and /api/gnss/cells.
 */
(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "–").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
  const levelColor = { "låg": "#2ea043", "medel": "#e3b341", "hög": "#f85149" };

  let altMap = null;
  let acLayer = null;
  let vsLayer = null;
  const vsMarkers = {};
  let lastVessels = [];
  let gridLayer = null;
  const markers = {};
  let lastAircraft = [];
  let lastGrid = null;
  let syncing = false;
  // Same ground scale in DELAD: MapLibre uses 512 px tiles, Leaflet 256 px, so
  // Leaflet zoom = MapLibre zoom + 1. Leaflet zooms fractionally (zoomSnap 0) to match exactly.
  const Z_OFF = 1;
  let ready = false;

  // Same vector silhouettes and colours as C2 (acicons.js), as inline SVG: crisp at any zoom / DPI.
  function acSizePx(zoom) { return zoom >= 9.5 ? 28 : zoom >= 6.5 ? 21 : 15; }
  function iconFor(a) {
    const I = window.STV_ICONS;
    const st = a.degraded ? "d" : "n";
    const s = Math.round(acSizePx(altMap ? altMap.getZoom() : 8) * (st === "d" ? 1.2 : 1));
    const track = a.track || a.heading || 0;
    const key = `${a.icon || "unknown"}|${st}|${a.owner || "civ"}|${s}|${Math.round(track)}`;
    if (a._altIconKey === key && a._altIcon) return a._altIcon;
    const icon = L.divIcon({
      className: "plane-icon",
      iconSize: [s, s],
      iconAnchor: [s / 2, s / 2],
      html: I ? I.svg(a.icon || "unknown", st, a.owner || "civ", s, track) : "",
    });
    a._altIconKey = key; a._altIcon = icon;
    return icon;
  }
  const SENSOR_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 40 40" shape-rendering="geometricPrecision"><path d="M20,4L34,32L6,32Z" fill="rgba(40,32,4,0.92)"/><path d="M20,4L34,32L6,32Z M20,14L20,26 M14,22L26,22" fill="none" stroke="#ffd84a" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/></svg>';
  let snLayer = null;
  const snMarkers = {};
  function renderSensors(list) {
    if (!snLayer) return;
    const stv = window.STV;
    const seen = new Set();
    for (const x of list || []) {
      const k = String(x.id);
      seen.add(k);
      const T = window.STV_TERMS || { sensor: "SENSOR" };
      const label = x.follows_home ? (x.family === "ais" ? "AIS-" : "ADS-B-") + T.sensor : (x.name || (x.family === "ais" ? "AIS-" : "ADS-B-") + T.sensor);
      const icon = L.divIcon({ className: "sensor-icon", iconSize: [22, 22], iconAnchor: [11, 13], html: SENSOR_SVG + `<span class="sn-lbl">${esc(label)}</span>` });
      const html = stv && stv.hoverHtml ? `<div class="hover-card alt">${stv.hoverHtml({ kind: "sn" }, x)}</div>` : esc(label);
      if (snMarkers[k]) snMarkers[k].setLatLng([x.lat, x.lon]).setIcon(icon).setTooltipContent(html).setPopupContent(html);
      else snMarkers[k] = L.marker([x.lat, x.lon], { icon, zIndexOffset: 2000 }).bindTooltip(html, { className: "stv-tip", direction: "auto", offset: [12, 0] }).bindPopup(html, { className: "stv-popup" }).addTo(snLayer);
    }
    for (const k of Object.keys(snMarkers)) if (!seen.has(k)) { snLayer.removeLayer(snMarkers[k]); delete snMarkers[k]; }
  }

  // Same info card as C2 (hover = tooltip, click/tap = popup).
  function card(kind, r) {
    const stv = window.STV;
    if (stv && typeof stv.hoverHtml === "function") return `<div class="hover-card alt">${stv.hoverHtml({ kind }, r)}</div>`;
    return kind === "ac" ? popupLegacy(r) : `<b>${esc(r.name || r.mmsi)}</b>`;
  }
  function popup(a) { return card("ac", a); }
  function popupLegacy(a) {
    return `<b>${esc(a.flight || a.icao)}</b>${a.degraded ? ' <span style="color:#ff7a18">⚠ NIC/NACp låg</span>' : ""}<br>
    ICAO: ${esc(a.icao)} · typ: ${esc(a.msg_type)}<br>
    Höjd: ${esc(a.alt_baro)} ft · kurs: ${esc(a.track || a.heading)}°<br>
    NIC: <b>${esc(a.nic)}</b> · NACp: ${esc(a.nac_p)} · SIL: ${esc(a.sil)} · Rc: ${esc(a.rc)} m<br>
    Källa: ${esc(a.source)}`;
  }

  function ensureMap() {
    if (altMap || typeof L === "undefined") return altMap;
    altMap = L.map("alt-map", {
      worldCopyJump: true,
      zoomControl: false,
      attributionControl: false,
      zoomSnap: 0,
      zoomDelta: 0.5,
      wheelPxPerZoomLevel: 120,
    }).setView([57.7, 12.4], 8);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      className: "dark-tiles",
      attribution: "&copy; OpenStreetMap-bidragsgivare",
    }).addTo(altMap);
    // Vessels get their own pane above the GNSS grid rectangles (overlayPane 400) so they stay
    // hoverable/tappable; aircraft markers are in markerPane (600) above both.
    altMap.createPane("stv-vessels");
    altMap.getPane("stv-vessels").style.zIndex = 450;
    acLayer = L.layerGroup().addTo(altMap);
    vsLayer = L.layerGroup().addTo(altMap);
    snLayer = L.layerGroup().addTo(altMap);
    gridLayer = L.layerGroup().addTo(altMap);
    altMap.on("moveend", () => {
      if (syncing) return;
      const stv = window.STV;
      if (!stv || !stv.map || stv.state.view === "alt") {
        /* still push to C2 so split stays in sync when this pane leads */
      }
      if (!stv || !stv.map || syncing) return;
      if (stv.state.view === "c2") return;
      syncing = true;
      try {
        const c = altMap.getCenter();
        stv.map.stop();
        stv.map.jumpTo({ center: [c.lng, c.lat], zoom: altMap.getZoom() - Z_OFF });
      } finally { syncing = false; }
    });
    // Right-click / long-press: same ANGE PEJLPLATS / ANGE SENSORPLATS menu as in C2.
    altMap.on("contextmenu", (e) => {
      const stv = window.STV;
      const oe = e.originalEvent || {};
      if (oe.preventDefault) oe.preventDefault();
      const t = oe.touches && oe.touches[0];
      if (stv && stv.openCtxMenu) stv.openCtxMenu(t ? t.clientX : oe.clientX, t ? t.clientY : oe.clientY, e.latlng.lat, e.latlng.lng);
    });
    // Only markers inside the (padded) view are drawn, so a whole-region feed stays fast.
    altMap.on("moveend", () => { renderAircraft(lastAircraft); renderVessels(lastVessels); });
    altMap.on("zoomend", () => { for (const k of Object.keys(markers)) delete markers[k]; acLayer.clearLayers(); renderAircraft(lastAircraft); });
    ready = true;
    return altMap;
  }

  function resize() {
    if (!altMap) return;
    altMap.invalidateSize();
  }

  function syncFromC2() {
    const stv = window.STV;
    if (!stv || !stv.map || !altMap || syncing) return;
    syncing = true;
    try {
      const c = stv.map.getCenter();
      altMap.setView([c.lat, c.lng], stv.map.getZoom() + Z_OFF, { animate: false });
    } finally { syncing = false; }
  }

  function renderAircraft(list) {
    if (!acLayer) return;
    lastAircraft = list || [];
    if ($("alt-lAc") && !$("alt-lAc").checked) {
      acLayer.clearLayers();
      Object.keys(markers).forEach((k) => delete markers[k]);
      renderFlagged(lastAircraft);
      return;
    }
    const flagOnly = $("alt-lFlagOnly") && $("alt-lFlagOnly").checked;
    const seen = new Set();
    const view = altMap ? altMap.getBounds().pad(0.25) : null;
    for (const a of lastAircraft) {
      if (a._lat == null || a._lng == null) continue;
      if (flagOnly && !a.degraded) continue;
      if (window.STV && window.STV.ownerPass && !window.STV.ownerPass(a)) continue;
      if (view && !view.contains([a._lat, a._lng])) continue;
      seen.add(a.icao);
      const m = markers[a.icao];
      if (m) {
        m.setLatLng([a._lat, a._lng]).setIcon(iconFor(a)).setPopupContent(popup(a)).setTooltipContent(popup(a));
        m.setZIndexOffset(a.degraded ? 1000 : 0);
      } else {
        markers[a.icao] = L.marker([a._lat, a._lng], {
          icon: iconFor(a),
          zIndexOffset: a.degraded ? 1000 : 0,
        }).bindPopup(popup(a), { className: "stv-popup" }).bindTooltip(popup(a), { className: "stv-tip", direction: "auto", offset: [12, 0] }).addTo(acLayer);
      }
    }
    for (const k of Object.keys(markers)) {
      if (!seen.has(k)) {
        acLayer.removeLayer(markers[k]);
        delete markers[k];
      }
    }
    renderFlagged(lastAircraft);
  }

  function renderVessels(list) {
    if (!vsLayer) return;
    lastVessels = list || [];
    const on = !$("alt-lVs") || $("alt-lVs").checked;
    const seen = new Set();
    const view = altMap ? altMap.getBounds().pad(0.25) : null;
    if (on) {
      for (const v of lastVessels) {
        if (v._lat == null || v._lng == null) continue;
        if (view && !view.contains([v._lat, v._lng])) continue;
        const k = String(v.mmsi);
        seen.add(k);
        const html = card("vs", v);
        const m = vsMarkers[k];
        if (m) m.setLatLng([v._lat, v._lng]).setPopupContent(html).setTooltipContent(html);
        else {
          vsMarkers[k] = L.circleMarker([v._lat, v._lng], { pane: "stv-vessels", radius: 4, color: "#070908", weight: 1, fillColor: "#4ad4e8", fillOpacity: 0.95 })
            .bindPopup(html, { className: "stv-popup" })
            .bindTooltip(html, { className: "stv-tip", direction: "auto", offset: [8, 0] })
            .addTo(vsLayer);
        }
      }
    }
    for (const k of Object.keys(vsMarkers)) {
      if (!seen.has(k)) { vsLayer.removeLayer(vsMarkers[k]); delete vsMarkers[k]; }
    }
  }

  function renderFlagged(list) {
    const fl = (list || []).filter((a) => a.degraded).sort((a, b) => (a.nic ?? 99) - (b.nic ?? 99));
    const nEl = $("alt-nFlag");
    if (nEl && nEl.textContent !== String(fl.length)) nEl.textContent = String(fl.length);
    const tb = $("alt-flagged") && $("alt-flagged").querySelector("tbody");
    if (!tb) return;
    const html = fl.length
      ? fl.map((a) =>
        `<tr data-icao="${esc(a.icao)}"><td>${esc((a.flight || "").trim() || "—")}</td><td>${esc(a.icao)}</td><td class="bad">${esc(a.nic)}</td><td>${esc(a.nac_p)}</td><td>${a.alt_baro != null ? Math.round(a.alt_baro) : "—"}</td></tr>`
      ).join("")
      : '<tr><td colspan="5" style="color:var(--text-dim)">Inga flaggade just nu</td></tr>';
    if (tb.innerHTML !== html) tb.innerHTML = html;
  }

  async function refreshGrid() {
    if (!gridLayer) return null;
    gridLayer.clearLayers();
    if ($("alt-lGrid") && !$("alt-lGrid").checked) return lastGrid;
    const win = $("alt-win") ? $("alt-win").value : "60";
    try {
      const r = await fetch(`/api/gnss/cells?window_min=${encodeURIComponent(win)}`);
      const d = await r.json();
      lastGrid = d;
      for (const c of (d.cells || [])) {
        const sw = c.bounds[0], ne = c.bounds[1];
        L.rectangle([[sw[0], sw[1]], [ne[0], ne[1]]], {
          color: levelColor[c.level] || "#2ea043",
          weight: 0.5,
          fillOpacity: c.level === "låg" ? 0.12 : 0.4,
        }).bindTooltip(
          `${(c.ratio * 100).toFixed(1)} % flaggade (${c.aircraft_flagged}/${c.aircraft} flygplan, ${c.positions} positioner)`
        ).addTo(gridLayer);
      }
      return d;
    } catch (err) {
      return null;
    }
  }

  function renderStats(status, grid) {
    const el = $("alt-stats");
    if (!el) return;
    const st = status || {};
    const feed = st.feed || {};
    const c = st.counts || {};
    const rows = [
      ["Källa", (feed.source || "–").toString()],
      ["Flygplan (aktuella)", c.aircraft ?? "–"],
      ["Flaggade (degraderade)", c.degraded ?? "–"],
      ["Andel flaggade", c.aircraft ? `${(100 * (c.degraded || 0) / c.aircraft).toFixed(1)} %` : "–"],
    ];
    if (grid) {
      rows.push(["Rutor i fönstret", (grid.cells || []).length]);
      rows.push(["Historik: positioner", grid.positions ?? "–"]);
      rows.push(["Historik: flaggade", grid.positions_flagged ?? "–"]);
    }
    const html = rows.map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("");
    if (el.innerHTML !== html) el.innerHTML = html;
  }

  async function onData() {
    const stv = window.STV;
    if (!stv) return;
    if (!altMap) ensureMap();
    renderAircraft(stv.state.aircraft || []);
    renderVessels(stv.state.vessels || []);
    renderSensors(stv.state.sensors || []);
    const grid = await refreshGrid();
    renderStats(stv.state.lastStatus, grid);
  }

  function bindPanel() {
    const flagged = $("alt-flagged");
    if (flagged) {
      flagged.addEventListener("click", (e) => {
        const tr = e.target.closest("tr[data-icao]");
        if (!tr || !altMap) return;
        const m = markers[tr.dataset.icao];
        if (m) {
          altMap.setView(m.getLatLng(), Math.max(altMap.getZoom(), 8));
          m.openPopup();
        }
      });
    }
    ["alt-lFlagOnly", "alt-lGrid", "alt-win", "alt-lVs"].forEach((id) => {
      const el = $(id);
      if (el) el.addEventListener("change", () => onData());
    });
    const ac = $("alt-lAc");
    if (ac) {
      ac.addEventListener("change", () => {
        if (!altMap || !acLayer) return;
        if (ac.checked) acLayer.addTo(altMap);
        else altMap.removeLayer(acLayer);
        renderAircraft(lastAircraft);
      });
    }
  }

  function init() {
    if (typeof L === "undefined") {
      const pane = $("alt-pane");
      if (pane) {
        const msg = document.createElement("div");
        msg.style.cssText = "position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--text-dim);z-index:5";
        msg.textContent = "Leaflet kunde inte laddas (nätverk krävs för rutnätsvy).";
        pane.appendChild(msg);
      }
      return;
    }
    ensureMap();
    bindPanel();
    syncFromC2();
    onData();
  }

  window.STVAlt = {
    resize,
    syncFromC2,
    refresh: onData,
    getMap: () => altMap,
    isSyncing: () => syncing,
  };

  if (window.STV && window.STV.map) init();
  else window.addEventListener("stv:ready", init, { once: true });
  window.addEventListener("stv:data", () => { if (ready || altMap) onData(); });
})();

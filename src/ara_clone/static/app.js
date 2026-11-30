/* ARA-clone C2 display — keyboard-first, dark-only, no official insignia. */
(() => {
  const PRESETS = [5, 20, 50, 100, 200];
  const state = {
    config: null,
    zoomKm: 50,
    layers: { hex: true, aircraft: true, rings: true, grid: true, alerts: true },
    alerts: [],
    aircraft: [],
    selectedId: null,
    help: false,
    lastStatus: null,
  };

  const darkStyle = {
    version: 8,
    name: "ara-c2-dark",
    glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    sources: {
      osm: { type: "vector", url: "https://tiles.openfreemap.org/planet" },
    },
    layers: [
      { id: "bg", type: "background", paint: { "background-color": "#070908" } },
      { id: "water", type: "fill", source: "osm", "source-layer": "water", paint: { "fill-color": "#0a1614" } },
      { id: "landcover", type: "fill", source: "osm", "source-layer": "landcover",
        paint: { "fill-color": "#0c1410", "fill-opacity": 0.5 } },
      { id: "park", type: "fill", source: "osm", "source-layer": "park",
        paint: { "fill-color": "#0c1410", "fill-opacity": 0.35 } },
      { id: "building", type: "fill", source: "osm", "source-layer": "building",
        paint: { "fill-color": "#121916", "fill-opacity": 0.6 } },
      { id: "road", type: "line", source: "osm", "source-layer": "transportation",
        minzoom: 7,
        paint: { "line-color": "#1a2a20", "line-width": 0.6 } },
      { id: "boundary", type: "line", source: "osm", "source-layer": "boundary",
        filter: ["==", ["get", "admin_level"], 2],
        paint: { "line-color": "#2a4a38", "line-width": 0.8, "line-opacity": 0.8 } },
      { id: "place", type: "symbol", source: "osm", "source-layer": "place",
        minzoom: 4,
        layout: {
          "text-field": ["get", "name"],
          "text-font": ["Noto Sans Regular"],
          "text-size": 11,
        },
        paint: { "text-color": "#6a8a72", "text-halo-color": "#070908", "text-halo-width": 1 },
      },
    ],
  };

  const map = new maplibregl.Map({
    container: "map",
    style: darkStyle,
    center: [12.4, 57.7],
    zoom: 8,
    attributionControl: false,
    dragRotate: false,
    pitchWithRotate: false,
  });

  function home() {
    const h = state.config?.home || { lat: 57.7, lon: 12.4, name: "Fotskal" };
    return h;
  }

  function zoomForRadius(radiusKm) {
    const el = document.getElementById("map");
    const width = Math.max(el.clientWidth, 320);
    const lat = home().lat;
    const metersPerPxDesired = (radiusKm * 2 * 1000) / width;
    const metersPerPxZ0 = (Math.cos((lat * Math.PI) / 180) * 2 * Math.PI * 6378137) / 256;
    return Math.log2(metersPerPxZ0 / metersPerPxDesired);
  }

  function setRange(km, { jump } = { jump: true }) {
    state.zoomKm = km;
    document.getElementById("range-readout").textContent = `R ${km} KM`;
    const h = home();
    const z = zoomForRadius(km);
    const fn = jump ? "jumpTo" : "easeTo";
    map[fn]({ center: [h.lon, h.lat], zoom: z, duration: jump ? 0 : 400 });
    updateRings();
  }

  function updateRings() {
    if (!map.getSource("rings")) return;
    const h = home();
    const feats = (state.config?.zoom_presets_km || PRESETS).map((km) => ({
      type: "Feature",
      properties: { km, active: km === state.zoomKm },
      geometry: { type: "Polygon", coordinates: [circle(h.lon, h.lat, km)] },
    }));
    map.getSource("rings").setData({ type: "FeatureCollection", features: feats });
    if (map.getSource("home")) {
      map.getSource("home").setData({
        type: "FeatureCollection",
        features: [{ type: "Feature", properties: { name: h.name }, geometry: { type: "Point", coordinates: [h.lon, h.lat] } }],
      });
    }
  }

  function circle(lon, lat, km, steps = 72) {
    const coords = [];
    const r = km / 6371.0;
    const lat1 = (lat * Math.PI) / 180;
    const lon1 = (lon * Math.PI) / 180;
    for (let i = 0; i <= steps; i++) {
      const br = (2 * Math.PI * i) / steps;
      const lat2 = Math.asin(Math.sin(lat1) * Math.cos(r) + Math.cos(lat1) * Math.sin(r) * Math.cos(br));
      const lon2 = lon1 + Math.atan2(Math.sin(br) * Math.sin(r) * Math.cos(lat1), Math.cos(r) - Math.sin(lat1) * Math.sin(lat2));
      coords.push([(lon2 * 180) / Math.PI, (lat2 * 180) / Math.PI]);
    }
    return coords;
  }

  function applyLayerVisibility() {
    const set = (id, on) => {
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
    };
    set("hex-fill", state.layers.hex);
    set("hex-line", state.layers.hex);
    set("ac-dot", state.layers.aircraft);
    set("ac-deg", state.layers.aircraft);
    set("rings-line", state.layers.rings);
    set("home-pt", state.layers.rings);
    set("alert-pt", state.layers.alerts);
    document.getElementById("sweep").style.display = state.layers.grid ? "block" : "none";
    document.querySelector(".crosshair").style.display = state.layers.grid ? "block" : "none";
    const on = Object.entries(state.layers).filter(([, v]) => v).map(([k]) => k.toUpperCase());
    document.getElementById("st-layers").textContent = "LAGER " + on.join(" ");
  }

  map.on("load", () => {
    map.addSource("hexes", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("aircraft", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("rings", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("home", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("alerts", { type: "geojson", data: { type: "FeatureCollection", features: [] } });

    map.addLayer({
      id: "hex-fill",
      type: "fill",
      source: "hexes",
      paint: {
        "fill-color": [
          "match", ["get", "band"],
          "red", "#ff7a18",
          "yellow", "#f5a623",
          "green", "#1a4a28",
          "insufficient", "#1a2620",
          "#1a2620",
        ],
        "fill-opacity": [
          "match", ["get", "band"],
          "red", 0.35,
          "yellow", 0.28,
          "green", 0.14,
          0.08,
        ],
      },
    });
    map.addLayer({
      id: "hex-line",
      type: "line",
      source: "hexes",
      paint: {
        "line-color": [
          "match", ["get", "band"],
          "red", "#ff7a18",
          "yellow", "#f5a623",
          "green", "#2a6b3a",
          "#1e3a28",
        ],
        "line-width": 0.8,
      },
    });
    map.addLayer({
      id: "rings-line",
      type: "line",
      source: "rings",
      paint: {
        "line-color": "#3dffc8",
        "line-width": ["case", ["==", ["get", "active"], true], 1.4, 0.5],
        "line-opacity": ["case", ["==", ["get", "active"], true], 0.85, 0.28],
      },
    });
    map.addLayer({
      id: "home-pt",
      type: "circle",
      source: "home",
      paint: { "circle-radius": 4, "circle-color": "#3dffc8", "circle-stroke-width": 1, "circle-stroke-color": "#070908" },
    });
    map.addLayer({
      id: "ac-dot",
      type: "circle",
      source: "aircraft",
      filter: ["!=", ["get", "degraded"], 1],
      paint: { "circle-radius": 3, "circle-color": "#7cff6b", "circle-stroke-width": 0.5, "circle-stroke-color": "#070908" },
    });
    map.addLayer({
      id: "ac-deg",
      type: "circle",
      source: "aircraft",
      filter: ["==", ["get", "degraded"], 1],
      paint: { "circle-radius": 5, "circle-color": "#ff7a18", "circle-stroke-width": 1, "circle-stroke-color": "#070908" },
    });
    map.addLayer({
      id: "alert-pt",
      type: "circle",
      source: "alerts",
      filter: ["==", ["get", "kind"], "hex"],
      paint: {
        "circle-radius": 7,
        "circle-color": ["match", ["get", "priority"], "P1", "#ff8a3d", "P2", "#f5a623", "#6a8a72"],
        "circle-stroke-width": 1.5,
        "circle-stroke-color": "#070908",
      },
    });

    boot();
  });

  map.on("mousemove", (e) => {
    document.getElementById("cur-lat").textContent = e.lngLat.lat.toFixed(5);
    document.getElementById("cur-lon").textContent = e.lngLat.lng.toFixed(5);
    const h = home();
    const brg = bearing(h.lat, h.lon, e.lngLat.lat, e.lngLat.lng);
    const rng = distanceKm(h.lat, h.lon, e.lngLat.lat, e.lngLat.lng);
    document.getElementById("cur-brg").textContent = `${brg.toFixed(0).padStart(3, "0")}°`;
    document.getElementById("cur-rng").textContent = `${rng.toFixed(1)} KM`;
  });

  function bearing(lat1, lon1, lat2, lon2) {
    const r1 = (lat1 * Math.PI) / 180, r2 = (lat2 * Math.PI) / 180;
    const d = ((lon2 - lon1) * Math.PI) / 180;
    const y = Math.sin(d) * Math.cos(r2);
    const x = Math.cos(r1) * Math.sin(r2) - Math.sin(r1) * Math.cos(r2) * Math.cos(d);
    return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
  }
  function distanceKm(lat1, lon1, lat2, lon2) {
    const r = 6371;
    const dLat = ((lat2 - lat1) * Math.PI) / 180;
    const dLon = ((lon2 - lon1) * Math.PI) / 180;
    const a = Math.sin(dLat / 2) ** 2 + Math.cos((lat1 * Math.PI) / 180) * Math.cos((lat2 * Math.PI) / 180) * Math.sin(dLon / 2) ** 2;
    return 2 * r * Math.asin(Math.min(1, Math.sqrt(a)));
  }

  function tickClock() {
    const now = new Date();
    const utc = now.toISOString().slice(11, 19);
    const loc = now.toLocaleTimeString("sv-SE", { timeZone: "Europe/Stockholm", hour12: false });
    document.getElementById("clock-utc").textContent = utc;
    document.getElementById("clock-loc").textContent = loc;
  }
  setInterval(tickClock, 1000);
  tickClock();

  /* Radar sweep overlay */
  const canvas = document.getElementById("sweep");
  const ctx = canvas.getContext("2d");
  let angle = 0;
  function resizeSweep() {
    const r = canvas.getBoundingClientRect();
    canvas.width = r.width;
    canvas.height = r.height;
  }
  window.addEventListener("resize", resizeSweep);
  resizeSweep();
  function drawSweep() {
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    if (state.layers.grid) {
      ctx.strokeStyle = "rgba(80,200,140,0.10)";
      ctx.lineWidth = 1;
      const step = 80;
      for (let x = (w / 2) % step; x < w; x += step) {
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
      }
      for (let y = (h / 2) % step; y < h; y += step) {
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
      }
      const cx = w / 2, cy = h / 2;
      const grad = ctx.createConicalGradient
        ? null
        : null;
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(angle);
      const g = ctx.createLinearGradient(0, 0, Math.max(w, h), 0);
      g.addColorStop(0, "rgba(61,255,200,0)");
      g.addColorStop(0.85, "rgba(61,255,200,0.00)");
      g.addColorStop(1, "rgba(61,255,200,0.18)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.arc(0, 0, Math.hypot(w, h) / 2, -0.45, 0);
      ctx.closePath();
      ctx.fill();
      ctx.strokeStyle = "rgba(61,255,200,0.45)";
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(Math.max(w, h), 0);
      ctx.stroke();
      ctx.restore();
      angle += 0.012;
    }
    requestAnimationFrame(drawSweep);
  }
  requestAnimationFrame(drawSweep);

  async function boot() {
    const cfg = await (await fetch("/api/config")).json();
    state.config = cfg;
    document.getElementById("home-label").textContent = (cfg.home?.name || "FOTSKAL").toUpperCase();
    setRange(50, { jump: true });
    applyLayerVisibility();
    await refresh();
    setInterval(refresh, 8000);
  }

  async function refresh() {
    try {
      const [st, hex, ac, al] = await Promise.all([
        fetch("/api/status").then((r) => r.json()),
        fetch("/api/hexes").then((r) => r.json()),
        fetch("/api/aircraft").then((r) => r.json()),
        fetch("/api/alerts").then((r) => r.json()),
      ]);
      state.lastStatus = st;
      state.alerts = al.alerts || [];
      state.aircraft = (ac.features || []).map((f) => ({ ...f.properties, _lng: f.geometry.coordinates[0], _lat: f.geometry.coordinates[1] }));
      if (map.getSource("hexes")) map.getSource("hexes").setData(hex);
      if (map.getSource("aircraft")) map.getSource("aircraft").setData(ac);
      if (map.getSource("alerts")) {
        map.getSource("alerts").setData({
          type: "FeatureCollection",
          features: state.alerts.filter((a) => a.lat != null).map((a) => ({
            type: "Feature",
            properties: a,
            geometry: { type: "Point", coordinates: [a.lon, a.lat] },
          })),
        });
      }
      renderAlerts();
      renderStatus(st);
      if (state.selectedId) selectById(state.selectedId, { pan: false });
    } catch (err) {
      document.getElementById("st-feed").textContent = "FEED FEL";
      document.getElementById("st-feed").className = "bad";
    }
  }

  function renderStatus(st) {
    const feed = st.feed || {};
    const ok = !!feed.ok;
    const el = document.getElementById("st-feed");
    el.textContent = ok ? `FEED ${(feed.source || "OK").toUpperCase()}` : `FEED FEL${feed.error ? " · " + String(feed.error).slice(0, 48) : ""}`;
    el.className = ok ? "ok" : "bad";
    document.getElementById("st-upd").textContent = "UPD " + (feed.last_update ? feed.last_update.slice(11, 19) : "--");
    document.getElementById("st-ac").textContent = "AC " + (st.counts?.aircraft || 0);
    const deg = document.getElementById("st-deg");
    deg.textContent = "DEG " + (st.counts?.degraded || 0);
    deg.className = (st.counts?.degraded || 0) > 0 ? "warn" : "";
    const al = document.getElementById("st-alert");
    const n = st.counts?.alerts || 0;
    const p1 = st.counts?.p1 || 0;
    al.textContent = `LARM ${n}` + (p1 ? `  P1 ${p1}` : "");
    al.className = p1 ? "warn" : "";
  }

  function renderAlerts() {
    const box = document.getElementById("alert-list");
    document.getElementById("alert-count").textContent = String(state.alerts.length);
    if (!state.alerts.length) {
      box.innerHTML = `<div class="alert p3"><div class="pri">—</div><div><div class="title">Inga larm i aktuell snapshot</div><div class="meta">NIC/NACp inom normalområde eller för få observationer</div></div></div>`;
      return;
    }
    box.innerHTML = state.alerts.map((a) => `
      <div class="alert ${a.priority.toLowerCase()}${a.id === state.selectedId ? " selected" : ""}" data-id="${a.id}">
        <div class="pri">${a.priority}</div>
        <div>
          <div class="title">${escapeHtml(a.title)}</div>
          <div class="meta">${a.bearing != null ? a.bearing.toFixed(0).padStart(3, "0") + "° / " : ""}${a.range_km != null ? a.range_km.toFixed(1) + " km" : ""} ${a.mgrs ? "· " + a.mgrs : ""}</div>
        </div>
      </div>`).join("");
    box.querySelectorAll(".alert[data-id]").forEach((el) => {
      el.addEventListener("click", () => selectById(el.dataset.id, { pan: true, detail: true }));
    });
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function selectById(id, { pan, detail } = { pan: true, detail: true }) {
    const alert = state.alerts.find((a) => a.id === id);
    const ac = !alert ? state.aircraft.find((a) => `ac-${a.icao}` === id || a.icao === id) : null;
    state.selectedId = id;
    renderAlerts();
    const target = alert || (ac && {
      title: ac.flight || ac.icao,
      detail: `ICAO ${ac.icao}  NIC ${ac.nic ?? "—"}  NACp ${ac.nac_p ?? "—"}`,
      lat: ac._lat, lon: ac._lng, mgrs: ac.mgrs, bearing: ac.bearing, range_km: ac.range_km,
      icao: ac.icao, flight: ac.flight, nic: ac.nic, nac_p: ac.nac_p, alt_baro: ac.alt_baro,
      priority: ac.degraded ? "P3" : "—",
    });
    if (target && pan && target.lat != null) {
      map.easeTo({ center: [target.lon, target.lat], duration: 350 });
    }
    if (detail !== false) showDetail(target);
  }

  function showDetail(t) {
    const el = document.getElementById("detail-body");
    if (!t) {
      el.classList.add("muted");
      el.textContent = "Tabblägg mål · Enter för detalj · Esc stänger";
      return;
    }
    el.classList.remove("muted");
    el.innerHTML = `<div class="kv">
      <span>ID</span><span>${escapeHtml(t.title || t.icao || "—")}</span>
      <span>PRIO</span><span>${t.priority || "—"}</span>
      <span>LAT</span><span>${t.lat != null ? t.lat.toFixed(5) : "—"}</span>
      <span>LON</span><span>${t.lon != null ? t.lon.toFixed(5) : "—"}</span>
      <span>MGRS</span><span>${t.mgrs || "—"}</span>
      <span>BRG</span><span>${t.bearing != null ? t.bearing.toFixed(0) + "°" : "—"}</span>
      <span>RNG</span><span>${t.range_km != null ? t.range_km.toFixed(1) + " km" : "—"}</span>
      <span>NIC</span><span>${t.nic ?? "—"}</span>
      <span>NACP</span><span>${t.nac_p ?? "—"}</span>
      <span>HÖJD</span><span>${t.alt_baro != null ? Math.round(t.alt_baro) + " ft" : "—"}</span>
    </div>
    <p style="margin-top:10px;color:var(--text-dim)">${escapeHtml(t.detail || "")}</p>`;
  }

  function selectableIds() {
    if (state.alerts.length) return state.alerts.map((a) => a.id);
    return state.aircraft.filter((a) => a.degraded).map((a) => `ac-${a.icao}`);
  }

  function cycle(delta) {
    const ids = selectableIds();
    if (!ids.length) return;
    let i = ids.indexOf(state.selectedId);
    if (i < 0) i = delta > 0 ? -1 : 0;
    i = (i + delta + ids.length) % ids.length;
    selectById(ids[i], { pan: true, detail: true });
  }

  function toggleHelp() {
    state.help = !state.help;
    document.getElementById("help").classList.toggle("hidden", !state.help);
  }

  async function ingestNow() {
    document.getElementById("st-feed").textContent = "FEED HÄMTAR…";
    try {
      const r = await fetch("/api/ingest", { method: "POST" });
      const j = await r.json();
      if (!j.ok) throw new Error(j.error || "ingest failed");
      await refresh();
    } catch (err) {
      document.getElementById("st-feed").textContent = "FEED FEL";
      document.getElementById("st-feed").className = "bad";
    }
  }

  window.addEventListener("keydown", (e) => {
    if (e.target && ["INPUT", "TEXTAREA"].includes(e.target.tagName)) return;
    const k = e.key;
    if (k === "?" || (k === "/" && e.shiftKey)) { e.preventDefault(); toggleHelp(); return; }
    if (k === "Escape") {
      if (state.help) { toggleHelp(); return; }
      state.selectedId = null;
      showDetail(null);
      renderAlerts();
      return;
    }
    if (k >= "1" && k <= "5") {
      const presets = state.config?.zoom_presets_km || PRESETS;
      const km = presets[Number(k) - 1];
      if (km) setRange(km, { jump: false });
      return;
    }
    const pan = 80;
    if (k === "ArrowLeft") { map.panBy([-pan, 0]); e.preventDefault(); return; }
    if (k === "ArrowRight" || k === "d" || k === "D") { map.panBy([pan, 0]); e.preventDefault(); return; }
    if (k === "ArrowUp" || k === "w" || k === "W") { map.panBy([0, -pan]); e.preventDefault(); return; }
    if (k === "ArrowDown" || k === "s" || k === "S") { map.panBy([0, pan]); e.preventDefault(); return; }
    if (k === "h" || k === "H") { setRange(state.zoomKm, { jump: false }); return; }
    if (k === "+" || k === "=") { map.zoomTo(map.getZoom() + 0.4); return; }
    if (k === "-" || k === "_") { map.zoomTo(map.getZoom() - 0.4); return; }
    if (k === "Tab") { e.preventDefault(); cycle(e.shiftKey ? -1 : 1); return; }
    if (k === "Enter") {
      if (state.selectedId) selectById(state.selectedId, { pan: true, detail: true });
      else cycle(1);
      return;
    }
    if (k === "a" || k === "A") { state.layers.aircraft = !state.layers.aircraft; applyLayerVisibility(); return; }
    if (k === "x" || k === "X") { state.layers.hex = !state.layers.hex; applyLayerVisibility(); return; }
    if (k === "r" || k === "R") { state.layers.rings = !state.layers.rings; applyLayerVisibility(); return; }
    if (k === "g" || k === "G") { state.layers.grid = !state.layers.grid; applyLayerVisibility(); return; }
    if (k === "l" || k === "L") { state.layers.alerts = !state.layers.alerts; applyLayerVisibility(); return; }
    if (k === "i" || k === "I") { ingestNow(); }
  });
})();

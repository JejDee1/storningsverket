/* Störningsverket C2 display — keyboard-first, dark-only, no official insignia. */
(() => {
  const PRESETS = [5, 20, 50, 100, 200];
  const VIEWS = ["c2", "alt", "split"];
  const VIEW_LABEL = { c2: "C2", alt: "RUTNÄT", split: "DELAD" };
  const state = {
    config: null,
    zoomKm: 50,
    view: "c2",
    layers: { hex: true, aircraft: true, vessels: true, rings: true, grid: true, alerts: true, spoof: true, heat: true },
    alerts: [],
    aircraft: [],
    vessels: [],
    selectedId: null,
    help: false,
    controls: false,
    controlsPos: null,
    trend: false,
    trendData: null,
    lastStatus: null,
    cursor: null,
    alertsSig: "",
    selectedDetail: null,
    playback: { active: false, frames: [], idx: 0, playing: false, speed: 1, clock: 0, frameTs: null, reqSeq: 0 },
  };
  const PB_SPEEDS = [1, 10, 60];

  const TICK_MS = 100;
  const utcFmt = new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  });
  const locFmt = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Stockholm", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  });

  function setText(id, text) {
    const el = typeof id === "string" ? document.getElementById(id) : id;
    if (!el) return;
    const next = text == null ? "" : String(text);
    if (el.textContent !== next) el.textContent = next;
  }
  function setClass(id, cls) {
    const el = typeof id === "string" ? document.getElementById(id) : id;
    if (el && el.className !== cls) el.className = cls;
  }

  const darkStyle = {
    version: 8,
    name: "stv-c2-dark",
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
    antialias: true,
    fadeDuration: 0,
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
    setText("range-readout", `R ${km} KM`);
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
    set("vs-dot", state.layers.vessels);
    set("rings-line", state.layers.rings);
    set("home-pt", state.layers.rings);
    set("alert-pt", state.layers.alerts);
    set("heat-fill", state.layers.heat);
    set("heat-line", state.layers.heat);
    set("spoof-line", state.layers.spoof);
    set("spoof-pt", state.layers.spoof);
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
    map.addSource("vessels", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("heat", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("spoof", { type: "geojson", data: { type: "FeatureCollection", features: [] } });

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
      id: "vs-dot",
      type: "circle",
      source: "vessels",
      paint: { "circle-radius": 3.2, "circle-color": "#4ad4e8", "circle-stroke-width": 0.5, "circle-stroke-color": "#070908" },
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

    /* Jammer probability heatmap: amber ramp by relative likelihood, 50 % region outlined. */
    map.addLayer({
      id: "heat-fill",
      type: "fill",
      source: "heat",
      paint: {
        "fill-color": ["interpolate", ["linear"], ["get", "rel"], 0, "#3a2a10", 0.3, "#a86a14", 0.7, "#f5a623", 1, "#ff7a18"],
        "fill-opacity": ["interpolate", ["linear"], ["get", "rel"], 0, 0.06, 0.2, 0.18, 1, 0.42],
        "fill-antialias": true,
      },
    }, "hex-fill");
    map.addLayer({
      id: "heat-line",
      type: "line",
      source: "heat",
      filter: ["==", ["get", "hpd"], 50],
      paint: { "line-color": "#f5a623", "line-width": 0.6, "line-opacity": 0.6 },
    });
    /* Spoofing layer: hollow rose rings + thin jump lines. Separate from jamming (filled amber). */
    map.addLayer({
      id: "spoof-line",
      type: "line",
      source: "spoof",
      filter: ["==", ["geometry-type"], "LineString"],
      paint: { "line-color": "#ff4f9a", "line-width": 1, "line-dasharray": [2, 2], "line-opacity": 0.75 },
    });
    map.addLayer({
      id: "spoof-pt",
      type: "circle",
      source: "spoof",
      filter: ["==", ["geometry-type"], "Point"],
      paint: {
        "circle-radius": ["match", ["get", "priority"], "P1", 9, "P2", 7, 5.5],
        "circle-color": "rgba(0,0,0,0)",
        "circle-stroke-width": ["match", ["get", "priority"], "P1", 2.2, 1.6],
        "circle-stroke-color": "#ff4f9a",
      },
    });

    boot();
  });

  map.on("mousemove", (e) => {
    state.cursor = { lat: e.lngLat.lat, lon: e.lngLat.lng };
  });

  map.on("moveend", () => {
    if (state.view !== "c2" && window.STVAlt && !window.STVAlt.isSyncing()) {
      window.STVAlt.syncFromC2();
    }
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

  function paintClock(now) {
    setText("clock-utc", utcFmt.format(now));
    setText("clock-loc", locFmt.format(now));
  }

  function paintCursor() {
    const c = state.cursor;
    if (!c) return;
    const h = home();
    const brg = bearing(h.lat, h.lon, c.lat, c.lon);
    const rng = distanceKm(h.lat, h.lon, c.lat, c.lon);
    setText("cur-lat", c.lat.toFixed(5));
    setText("cur-lon", c.lon.toFixed(5));
    setText("cur-brg", `${brg.toFixed(0).padStart(3, "0")}°`);
    setText("cur-rng", `${rng.toFixed(1)} KM`);
  }

  /* Radar sweep overlay (animation only; readouts use the shared tick). */
  const canvas = document.getElementById("sweep");
  const ctx = canvas.getContext("2d", { alpha: true, desynchronized: true });
  let angle = 0;
  function resizeSweep() {
    const r = canvas.getBoundingClientRect();
    const dpr = Math.max(1, window.devicePixelRatio || 1);
    canvas.width = Math.round(r.width * dpr);
    canvas.height = Math.round(r.height * dpr);
    canvas.style.width = `${r.width}px`;
    canvas.style.height = `${r.height}px`;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
  }
  window.addEventListener("resize", resizeSweep);
  resizeSweep();
  function drawSweep() {
    const r = canvas.getBoundingClientRect();
    const w = r.width, h = r.height;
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
    setText("home-label", (cfg.home?.name || "FOTSKAL").toUpperCase());
    setRange(50, { jump: true });
    applyLayerVisibility();
    await refresh();
    setInterval(refresh, 8000);
    setInterval(tick, TICK_MS);
    tick();
  }

  function tick() {
    playbackTick();
    const now = new Date();
    paintClock(now);
    paintCursor();
    if (state.lastStatus) paintStatus(state.lastStatus);
    paintControls();
  }

  async function loadHeatmap(recompute) {
    try {
      if (recompute) {
        setText("st-heat", "SANNOLIKHET RÄKNAR…");
        await fetch("/api/localize", { method: "POST" });
      }
      const at = state.playback?.active && state.playback.frameTs ? "?at=" + encodeURIComponent(state.playback.frameTs) : "";
      const fc = await (await fetch("/api/heatmap" + at)).json();
      state.heat = fc;
      const sig = fc.meta ? fc.meta.ts + "|" + fc.meta.n_cells : "none";
      if (sig !== state.heatSig && map.getSource("heat")) {
        state.heatSig = sig;
        map.getSource("heat").setData({ type: "FeatureCollection", features: fc.features || [] });
      }
      const m = fc.meta;
      setText("st-heat", m ? `SANNOLIKHET 50% ${Math.round(m.area_50_km2 || 0)} KM² · 90% ${Math.round(m.area_90_km2 || 0)} KM²` : "SANNOLIKHET --");
    } catch (err) {
      setText("st-heat", "SANNOLIKHET FEL");
    }
  }

  async function refresh() {
    if (state.playback.active) return;
    try {
      const [st, hex, ac, vs, al, sp] = await Promise.all([
        fetch("/api/status").then((r) => r.json()),
        fetch("/api/hexes").then((r) => r.json()),
        fetch("/api/aircraft").then((r) => r.json()),
        fetch("/api/vessels").then((r) => r.json()),
        fetch("/api/alerts").then((r) => r.json()),
        fetch("/api/spoofing").then((r) => r.json()),
      ]);
      state.spoof = sp;
      if (map.getSource("spoof")) map.getSource("spoof").setData({ type: "FeatureCollection", features: sp.features || [] });
      state.lastStatus = st;
      state.alerts = al.alerts || [];
      state.aircraft = (ac.features || []).map((f) => ({ ...f.properties, _lng: f.geometry.coordinates[0], _lat: f.geometry.coordinates[1] }));
      state.vessels = (vs.features || []).map((f) => ({ ...f.properties, _lng: f.geometry.coordinates[0], _lat: f.geometry.coordinates[1] }));
      if (map.getSource("hexes")) map.getSource("hexes").setData(hex);
      if (map.getSource("aircraft")) map.getSource("aircraft").setData(ac);
      if (map.getSource("vessels")) map.getSource("vessels").setData(vs);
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
      if (state.layers.heat) loadHeatmap(false);
      if (state.selectedId) selectById(state.selectedId, { pan: false, detail: true });
      window.dispatchEvent(new Event("stv:data"));
    } catch (err) {
      state.lastStatus = { feed: { ok: false, error: String(err) }, counts: {} };
    }
  }

  function paintStatus(st) {
    const feed = st.feed || {};
    const ok = !!feed.ok;
    const err = feed.error ? " · " + String(feed.error).slice(0, 48) : "";
    setText("st-feed", ok ? `FEED ${(feed.source || "OK").toUpperCase()}` : `FEED FEL${err}`);
    setClass("st-feed", ok ? "ok" : "bad");
    setText("st-upd", "UPD " + (feed.last_update ? feed.last_update.slice(11, 19) : "--:--:--"));
    setText("st-ac", "AC " + (st.counts?.aircraft || 0));
    setText("st-vs", "VS " + (st.counts?.vessels || 0));
    setText("st-deg", "DEG " + (st.counts?.degraded || 0));
    setClass("st-deg", (st.counts?.degraded || 0) > 0 ? "warn" : "");
    const xs = st.crosscheck?.agreement;
    setText("st-xs", xs && xs.n_checked ? `XS ${xs.n_agree}/${xs.n_checked}` : "XS --");
    setClass("st-xs", xs && xs.n_checked && xs.n_agree * 2 < xs.n_checked ? "warn" : "");
    setText("st-spf", "SPF " + (st.counts?.spoof || 0));
    setClass("st-spf", (st.counts?.spoof || 0) > 0 ? "spoof" : "");
    const n = st.counts?.alerts || 0;
    const p1 = st.counts?.p1 || 0;
    setText("st-alert", `LARM ${n}` + (p1 ? `  P1 ${p1}` : ""));
    setClass("st-alert", p1 ? "warn" : "");
  }

  function renderAlerts() {
    const box = document.getElementById("alert-list");
    const sig = JSON.stringify(state.alerts.map((a) => [a.id, a.priority, a.title, a.bearing, a.range_km, a.mgrs])) + "|" + (state.selectedId || "");
    if (sig === state.alertsSig) {
      setText("alert-count", String(state.alerts.length));
      return;
    }
    state.alertsSig = sig;
    setText("alert-count", String(state.alerts.length));
    if (!state.alerts.length) {
      box.innerHTML = `<div class="alert p3"><div class="pri">—</div><div><div class="title">Inga larm i aktuell snapshot</div><div class="meta">NIC/NACp inom normalområde eller för få observationer</div></div></div>`;
      return;
    }
    box.innerHTML = state.alerts.map((a) => `
      <div class="alert ${a.priority.toLowerCase()}${a.alert_class === "spoofing" ? " cls-spoofing" : ""}${a.id === state.selectedId ? " selected" : ""}" data-id="${a.id}">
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
    const vs = !alert && !ac ? state.vessels.find((v) => `vs-${v.mmsi}` === id || v.mmsi === id) : null;
    state.selectedId = id;
    renderAlerts();
    const target = alert || (ac && {
      title: ac.flight || ac.icao,
      detail: `ICAO ${ac.icao}  NIC ${ac.nic ?? "—"}  NACp ${ac.nac_p ?? "—"}`,
      lat: ac._lat, lon: ac._lng, mgrs: ac.mgrs, bearing: ac.bearing, range_km: ac.range_km,
      icao: ac.icao, flight: ac.flight, nic: ac.nic, nac_p: ac.nac_p, alt_baro: ac.alt_baro,
      nic_basis: ac.nic_basis, nic_floor: ac.nic_floor, ac_type: ac.ac_type,
      priority: ac.degraded ? "P3" : "—",
    }) || (vs && {
      title: vs.name || vs.mmsi,
      detail: `AIS ${vs.source || ""}  MMSI ${vs.mmsi}  SOG ${vs.sog ?? "—"} kn`,
      lat: vs._lat, lon: vs._lng, mgrs: vs.mgrs, bearing: vs.bearing, range_km: vs.range_km,
      icao: vs.mmsi, nic: "—", nac_p: "—", alt_baro: null,
      priority: "—",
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
      <span>NIC-BAS</span><span>${t.nic_basis === "icao" ? "INLÄRD (ICAO) " + t.nic_floor : t.nic_basis === "type" ? "INLÄRD (TYP " + escapeHtml(t.ac_type || "") + ") " + t.nic_floor : t.nic_basis === "fixed" ? "FAST < 7" : "—"}</span>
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



  function exportNow(kml) {
    const path = kml ? "/api/export.kml" : "/api/export.geojson";
    const name = kml ? "storningsverket.kml" : "storningsverket.geojson";
    const a = document.createElement("a");
    a.href = path;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }
  function toggleTrend() {
    state.trend = !state.trend;
    document.getElementById("trend-panel").classList.toggle("hidden", !state.trend);
    if (state.trend) loadTrends();
  }
  async function loadTrends() {
    try {
      const data = await (await fetch("/api/trends?hours=24")).json();
      state.trendData = data;
      drawTrends();
    } catch (err) {
      setText("trend-legend", "Kunde inte hämta trend: " + err);
    }
  }
  function drawTrends() {
    const data = state.trendData;
    const canvas = document.getElementById("trend-chart");
    if (!data || !canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    const series = data.hex_series || [];
    setText("trend-meta", "Hex-historik " + data.hours + " h, " + series.length + " buckor. T stänger.");
    if (series.length < 2) {
      setText("trend-legend", "För få buckor i fönstret. Kör ingest över tid for att fylla serien.");
      return;
    }
    const ys = series.map((s) => Number(s.pct_bad) || 0);
    const maxY = Math.max(10, ...ys);
    ctx.strokeStyle = "#3a4a40";
    ctx.lineWidth = 1;
    [2, 10].forEach((th) => {
      const y = h - 16 - ((th / maxY) * (h - 32));
      ctx.beginPath(); ctx.moveTo(24, y); ctx.lineTo(w - 8, y); ctx.stroke();
    });
    ctx.strokeStyle = "#f5a623";
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ys.forEach((v, i) => {
      const x = 24 + (i / (ys.length - 1)) * (w - 36);
      const y = h - 16 - ((v / maxY) * (h - 32));
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
    const last = series[series.length - 1];
    setText("trend-legend", "Senaste pct_bad " + Number(last.pct_bad).toFixed(1) + " %; röda hex " + (last.n_red || 0) + ", gula " + (last.n_yellow || 0));
  }

  function helpFocusables() {
    const root = document.getElementById("help");
    if (!root) return [];
    return [...root.querySelectorAll("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])")]
      .filter((el) => !el.disabled && el.getAttribute("aria-hidden") !== "true");
  }

  function setHelpOpen(open) {
    state.help = !!open;
    const el = document.getElementById("help");
    const btn = document.getElementById("help-btn");
    if (!el) return;
    el.classList.toggle("hidden", !state.help);
    el.setAttribute("aria-hidden", state.help ? "false" : "true");
    if (btn) btn.setAttribute("aria-expanded", state.help ? "true" : "false");
    if (state.help) {
      state.helpPrevFocus = document.activeElement;
      const close = document.getElementById("help-close");
      requestAnimationFrame(() => (close || el).focus());
    } else if (state.helpPrevFocus && typeof state.helpPrevFocus.focus === "function") {
      state.helpPrevFocus.focus();
      state.helpPrevFocus = null;
    }
  }

  function toggleHelp() {
    setHelpOpen(!state.help);
  }

  async function ingestNow() {
    state.lastStatus = {
      ...(state.lastStatus || {}),
      feed: { ...(state.lastStatus?.feed || {}), ok: true, source: "HÄMTAR", error: null },
    };
    try {
      const r = await fetch("/api/ingest", { method: "POST" });
      const j = await r.json();
      if (!j.ok) throw new Error(j.error || "ingest failed");
      await refresh();
    } catch (err) {
      state.lastStatus = { feed: { ok: false, error: String(err) }, counts: (state.lastStatus && state.lastStatus.counts) || {} };
    }
  }

  /* ---- Actions: one registry shared by the keyboard and the REGLAGE panel ---- */
  function zoomPreset(n) {
    const presets = state.config?.zoom_presets_km || PRESETS;
    const km = presets[n - 1];
    if (km) setRange(km, { jump: false });
  }
  function toggleLayer(name) {
    state.layers[name] = !state.layers[name];
    applyLayerVisibility();
  }
  function toggleHeat() {
    state.layers.heat = !state.layers.heat;
    applyLayerVisibility();
    if (state.layers.heat) loadHeatmap(false);
  }
  function recomputeHeat() {
    state.layers.heat = true;
    applyLayerVisibility();
    loadHeatmap(true);
  }
  function escapeAction() {
    if (state.trend) { toggleTrend(); return; }
    state.selectedId = null;
    showDetail(null);
    renderAlerts();
  }
  function openDetail() {
    if (state.selectedId) selectById(state.selectedId, { pan: true, detail: true });
    else cycle(1);
  }
  const PAN_PX = 80;
  const ACTIONS = {
    "zoom-1": () => zoomPreset(1),
    "zoom-2": () => zoomPreset(2),
    "zoom-3": () => zoomPreset(3),
    "zoom-4": () => zoomPreset(4),
    "zoom-5": () => zoomPreset(5),
    "zoom-in": () => map.zoomTo(map.getZoom() + 0.4),
    "zoom-out": () => map.zoomTo(map.getZoom() - 0.4),
    "home": () => setRange(state.zoomKm, { jump: false }),
    "pan-left": () => map.panBy([-PAN_PX, 0]),
    "pan-right": () => map.panBy([PAN_PX, 0]),
    "pan-up": () => map.panBy([0, -PAN_PX]),
    "pan-down": () => map.panBy([0, PAN_PX]),
    "view-c2": () => setView("c2"),
    "view-alt": () => setView("alt"),
    "view-split": () => setView("split"),
    "view-cycle": () => cycleView(),
    "layer-aircraft": () => toggleLayer("aircraft"),
    "layer-vessels": () => toggleLayer("vessels"),
    "layer-hex": () => toggleLayer("hex"),
    "layer-rings": () => toggleLayer("rings"),
    "layer-grid": () => toggleLayer("grid"),
    "layer-alerts": () => toggleLayer("alerts"),
    "layer-spoof": () => toggleLayer("spoof"),
    "layer-heat": () => toggleHeat(),
    "heat-recompute": () => recomputeHeat(),
    "alert-next": () => cycle(1),
    "alert-prev": () => cycle(-1),
    "alert-detail": () => openDetail(),
    "alert-close": () => escapeAction(),
    "pb-toggle": () => setPlayback(!state.playback.active),
    "pb-play": () => togglePlay(),
    "pb-back1": () => stepPlayback(-1),
    "pb-fwd1": () => stepPlayback(1),
    "pb-back10": () => stepPlayback(-10),
    "pb-fwd10": () => stepPlayback(10),
    "pb-first": () => stepPlayback(-1e9),
    "pb-last": () => stepPlayback(1e9),
    "pb-speed": () => cycleSpeed(),
    "ingest": () => { if (!state.playback.active) ingestNow(); },
    "trend": () => toggleTrend(),
    "export-geojson": () => exportNow(false),
    "export-kml": () => exportNow(true),
    "help": () => toggleHelp(),
    "controls": () => setControlsOpen(!state.controls),
  };
  const PB_ONLY = new Set(["pb-play", "pb-back1", "pb-fwd1", "pb-back10", "pb-fwd10", "pb-first", "pb-last", "pb-speed"]);
  function runAction(id) {
    const fn = ACTIONS[id];
    if (!fn) return false;
    if (PB_ONLY.has(id) && !state.playback.active) return false;
    fn();
    return true;
  }

  /* Keyboard map -> action id. Shift variants are resolved in keyAction(). */
  const KEYMAP = {
    "1": "zoom-1", "2": "zoom-2", "3": "zoom-3", "4": "zoom-4", "5": "zoom-5",
    "+": "zoom-in", "=": "zoom-in", "-": "zoom-out", "_": "zoom-out",
    "h": "home",
    "ArrowLeft": "pan-left", "ArrowRight": "pan-right", "d": "pan-right",
    "ArrowUp": "pan-up", "w": "pan-up", "ArrowDown": "pan-down", "s": "pan-down",
    "v": "view-cycle",
    "a": "layer-aircraft", "f": "layer-vessels", "x": "layer-hex", "r": "layer-rings",
    "g": "layer-grid", "l": "layer-alerts", "p": "layer-spoof", "k": "layer-heat",
    "Enter": "alert-detail", "Escape": "alert-close", "Tab": "alert-next",
    "y": "pb-toggle", "t": "trend", "e": "export-geojson", "i": "ingest", "b": "controls", "?": "help",
  };
  const PB_KEYMAP = {
    " ": "pb-play", "Spacebar": "pb-play", ",": "pb-back1", ".": "pb-fwd1", "[": "pb-back10", "]": "pb-fwd10",
    "Home": "pb-first", "End": "pb-last", "m": "pb-speed",
  };
  function keyAction(e) {
    const raw = e.key;
    const k = raw.length === 1 ? raw.toLowerCase() : raw;
    if (raw === "?" || (raw === "/" && e.shiftKey)) return "help";
    if (k === "k" && e.shiftKey) return "heat-recompute";
    if (k === "e" && e.shiftKey) return "export-kml";
    if (k === "Tab" && e.shiftKey) return "alert-prev";
    if (state.playback.active) {
      if (PB_KEYMAP[k]) return PB_KEYMAP[k];
      if (k === "i") return null; // no live ingest while reviewing history
    }
    return KEYMAP[k] || null;
  }
  const NO_PREVENT = new Set(["zoom-1", "zoom-2", "zoom-3", "zoom-4", "zoom-5", "zoom-in", "zoom-out", "home", "alert-detail", "alert-close"]);

  window.addEventListener("keydown", (e) => {
    if (e.target && ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName) && e.target.type !== "range" && !state.help) return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key;
    if (state.help) {
      if (k === "Tab") {
        e.preventDefault();
        const list = helpFocusables();
        if (!list.length) return;
        let i = list.indexOf(document.activeElement);
        if (e.shiftKey) i = (i <= 0 ? list.length - 1 : i - 1);
        else i = (i < 0 || i >= list.length - 1 ? 0 : i + 1);
        list[i].focus();
        return;
      }
      if (k === "Escape" || k === "?" || (k === "/" && e.shiftKey)) {
        e.preventDefault();
        setHelpOpen(false);
      }
      return;
    }
    // A focused on-screen button handles its own Space/Enter (native click), never both.
    if ((k === " " || k === "Enter") && e.target && e.target.tagName === "BUTTON") return;
    const id = keyAction(e);
    if (!id) return;
    if (!NO_PREVENT.has(id)) e.preventDefault();
    runAction(id);
  });

  /* ---- REGLAGE: floating on-screen control panel (same actions as the keyboard) ---- */
  const CTL_OPEN_KEY = "stv.reglage.open";
  const CTL_POS_KEY = "stv.reglage.pos";
  function lsGet(key) { try { return window.localStorage.getItem(key); } catch (_) { return null; } }
  function lsSet(key, val) { try { window.localStorage.setItem(key, val); } catch (_) { /* private mode */ } }
  const ctlEl = document.getElementById("reglage");
  const ctlBtn = document.getElementById("reglage-btn");
  function clampControls(x, y) {
    if (!ctlEl) return { x, y };
    const w = ctlEl.offsetWidth || 320, h = ctlEl.offsetHeight || 200;
    const maxX = Math.max(0, window.innerWidth - w), maxY = Math.max(0, window.innerHeight - h);
    return { x: Math.round(Math.min(Math.max(0, x), maxX)), y: Math.round(Math.min(Math.max(0, y), maxY)) };
  }
  function placeControls(x, y, save) {
    if (!ctlEl) return;
    const p = clampControls(x, y);
    ctlEl.style.left = p.x + "px";
    ctlEl.style.top = p.y + "px";
    state.controlsPos = p;
    if (save) lsSet(CTL_POS_KEY, JSON.stringify(p));
  }
  function setControlsOpen(open) {
    state.controls = !!open;
    if (ctlEl) {
      ctlEl.classList.toggle("hidden", !state.controls);
      ctlEl.setAttribute("aria-hidden", state.controls ? "false" : "true");
    }
    if (ctlBtn) {
      ctlBtn.setAttribute("aria-expanded", state.controls ? "true" : "false");
      ctlBtn.classList.toggle("active", state.controls);
    }
    lsSet(CTL_OPEN_KEY, state.controls ? "1" : "0");
    if (state.controls) {
      let p = state.controlsPos;
      if (!p) {
        try { p = JSON.parse(lsGet(CTL_POS_KEY) || "null"); } catch (_) { p = null; }
      }
      if (!p || typeof p.x !== "number" || typeof p.y !== "number") {
        p = { x: window.innerWidth - (ctlEl ? ctlEl.offsetWidth : 340) - 316, y: 56 };
      }
      placeControls(p.x, p.y, false);
      paintControls();
    }
  }
  /* Active / disabled state, painted on the shared tick; only changed attributes are touched. */
  function controlActive(id) {
    const L = state.layers, pb = state.playback;
    switch (id) {
      case "zoom-1": case "zoom-2": case "zoom-3": case "zoom-4": case "zoom-5": {
        const presets = state.config?.zoom_presets_km || PRESETS;
        return presets[Number(id.slice(5)) - 1] === state.zoomKm;
      }
      case "view-c2": return state.view === "c2";
      case "view-alt": return state.view === "alt";
      case "view-split": return state.view === "split";
      case "layer-aircraft": return L.aircraft;
      case "layer-vessels": return L.vessels;
      case "layer-hex": return L.hex;
      case "layer-rings": return L.rings;
      case "layer-grid": return L.grid;
      case "layer-alerts": return L.alerts;
      case "layer-spoof": return L.spoof;
      case "layer-heat": return L.heat;
      case "pb-toggle": return pb.active;
      case "pb-play": return pb.active && pb.playing;
      case "trend": return state.trend;
      case "help": return state.help;
      case "alert-detail": return !!state.selectedId;
      default: return null; // momentary button
    }
  }
  function controlDisabled(id) {
    if (PB_ONLY.has(id)) return !state.playback.active;
    if (id === "ingest") return state.playback.active;
    return false;
  }
  function paintControls() {
    if (!ctlEl || !state.controls) return;
    ctlEl.querySelectorAll("button[data-act]").forEach((btn) => {
      const id = btn.dataset.act;
      const on = controlActive(id);
      if (on !== null) {
        const want = on ? "true" : "false";
        if (btn.getAttribute("aria-pressed") !== want) btn.setAttribute("aria-pressed", want);
        if (btn.classList.contains("on") !== !!on) btn.classList.toggle("on", !!on);
      }
      const dis = controlDisabled(id);
      if (btn.disabled !== dis) btn.disabled = dis;
    });
    setText("ctl-play-label", state.playback.playing ? "PAUSA" : "SPELA");
    setText("ctl-speed-label", "HAST " + state.playback.speed + "×");
  }
  if (ctlEl) {
    ctlEl.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-act]");
      if (!btn || btn.disabled) return;
      runAction(btn.dataset.act);
      paintControls();
    });
    // Mouse clicks must not steal focus from the map/keyboard flow.
    ctlEl.addEventListener("mousedown", (e) => {
      if (e.target.closest("button")) e.preventDefault();
    });
    const handle = document.getElementById("reglage-head");
    let drag = null;
    if (handle) {
      handle.addEventListener("pointerdown", (e) => {
        if (e.target.closest("button")) return;
        const r = ctlEl.getBoundingClientRect();
        drag = { id: e.pointerId, dx: e.clientX - r.left, dy: e.clientY - r.top };
        handle.setPointerCapture(e.pointerId);
        ctlEl.classList.add("dragging");
        e.preventDefault();
      });
      handle.addEventListener("pointermove", (e) => {
        if (!drag || e.pointerId !== drag.id) return;
        placeControls(e.clientX - drag.dx, e.clientY - drag.dy, false);
      });
      const end = (e) => {
        if (!drag || e.pointerId !== drag.id) return;
        drag = null;
        ctlEl.classList.remove("dragging");
        if (state.controlsPos) lsSet(CTL_POS_KEY, JSON.stringify(state.controlsPos));
      };
      handle.addEventListener("pointerup", end);
      handle.addEventListener("pointercancel", end);
    }
    window.addEventListener("resize", () => {
      if (state.controls && state.controlsPos) placeControls(state.controlsPos.x, state.controlsPos.y, true);
    });
  }
  if (ctlBtn) ctlBtn.addEventListener("click", () => setControlsOpen(!state.controls));
  // Top-bar buttons: a mouse click must not leave focus on the button, otherwise a later
  // Space/Enter would re-trigger it instead of reaching the keyboard map.
  document.querySelectorAll(".hud-tools button").forEach((btn) => {
    btn.addEventListener("mousedown", (e) => e.preventDefault());
  });
  setControlsOpen(lsGet(CTL_OPEN_KEY) === "1");

  /* ---- Playback: historical frames from SQLite on the shared tick ---- */
  const tsMs = (ts) => Date.parse(ts);
  function pbFmt(ts) {
    if (!ts) return "--";
    const d = new Date(ts);
    return d.toISOString().slice(5, 16).replace("T", " ") + "Z";
  }
  function paintPlayback() {
    const pb = state.playback;
    setText("pb-state", pb.playing ? "SPELAR" : "PAUS");
    setClass("pb-state", pb.playing ? "pb-state on" : "pb-state");
    setText("pb-speed", pb.speed + "×");
    setText("pb-time", pbFmt(pb.frameTs));
    setText("pb-frame", `${pb.frames.length ? pb.idx + 1 : 0}/${pb.frames.length}`);
    const slider = document.getElementById("pb-slider");
    if (slider && String(slider.max) !== String(Math.max(0, pb.frames.length - 1))) slider.max = String(Math.max(0, pb.frames.length - 1));
    if (slider && document.activeElement !== slider && slider.value !== String(pb.idx)) slider.value = String(pb.idx);
  }
  async function loadFrame(idx) {
    const pb = state.playback;
    if (!pb.frames.length) return;
    idx = Math.max(0, Math.min(pb.frames.length - 1, idx));
    pb.idx = idx;
    const ts = pb.frames[idx];
    if (ts === pb.frameTs) return;
    pb.frameTs = ts;
    const seq = ++pb.reqSeq;
    try {
      const fr = await (await fetch("/api/playback/frame?ts=" + encodeURIComponent(ts))).json();
      if (seq !== pb.reqSeq || !pb.active) return; // a newer frame was requested
      state.alerts = fr.alerts || [];
      state.aircraft = (fr.aircraft.features || []).map((f) => ({ ...f.properties, _lng: f.geometry.coordinates[0], _lat: f.geometry.coordinates[1] }));
      state.vessels = (fr.vessels.features || []).map((f) => ({ ...f.properties, _lng: f.geometry.coordinates[0], _lat: f.geometry.coordinates[1] }));
      if (map.getSource("hexes")) map.getSource("hexes").setData(fr.hexes);
      if (map.getSource("aircraft")) map.getSource("aircraft").setData(fr.aircraft);
      if (map.getSource("vessels")) map.getSource("vessels").setData(fr.vessels);
      if (map.getSource("spoof")) map.getSource("spoof").setData({ type: "FeatureCollection", features: fr.spoofing.features || [] });
      if (map.getSource("alerts")) {
        map.getSource("alerts").setData({
          type: "FeatureCollection",
          features: state.alerts.filter((a) => a.lat != null).map((a) => ({ type: "Feature", properties: a, geometry: { type: "Point", coordinates: [a.lon, a.lat] } })),
        });
      }
      state.lastStatus = {
        feed: { ok: true, source: "UPPSPELNING", last_update: fr.ts },
        counts: fr.counts,
        crosscheck: null,
      };
      renderAlerts();
      if (state.layers.heat) loadHeatmap(false);
    } catch (err) {
      setText("pb-time", "FEL");
    }
  }
  async function setPlayback(on) {
    const pb = state.playback;
    if (on === pb.active) return;
    pb.active = on;
    document.getElementById("playback-bar").classList.toggle("hidden", !on);
    if (!on) {
      pb.playing = false;
      pb.frameTs = null;
      setText("st-pb", "");
      await refresh();
      if (state.layers.heat) loadHeatmap(false);
      return;
    }
    setText("st-pb", "HISTORIK");
    const rng = await (await fetch("/api/playback/range?hours=24")).json();
    pb.frames = rng.frames || [];
    pb.playing = false;
    pb.idx = Math.max(0, pb.frames.length - 1);
    pb.frameTs = null;
    pb.clock = pb.frames.length ? tsMs(pb.frames[pb.idx]) : 0;
    paintPlayback();
    await loadFrame(pb.idx);
  }
  function stepPlayback(delta) {
    const pb = state.playback;
    if (!pb.active || !pb.frames.length) return;
    const idx = Math.max(0, Math.min(pb.frames.length - 1, pb.idx + delta));
    pb.clock = tsMs(pb.frames[idx]);
    loadFrame(idx);
  }
  function togglePlay() {
    const pb = state.playback;
    if (!pb.active || !pb.frames.length) return;
    if (!pb.playing && pb.idx >= pb.frames.length - 1) { pb.idx = 0; pb.clock = tsMs(pb.frames[0]); loadFrame(0); }
    pb.playing = !pb.playing;
  }
  function cycleSpeed() {
    const pb = state.playback;
    pb.speed = PB_SPEEDS[(PB_SPEEDS.indexOf(pb.speed) + 1) % PB_SPEEDS.length];
  }
  function playbackTick() {
    const pb = state.playback;
    if (!pb.active) return;
    if (pb.playing && pb.frames.length) {
      pb.clock += TICK_MS * pb.speed;
      let idx = pb.idx;
      while (idx + 1 < pb.frames.length && tsMs(pb.frames[idx + 1]) <= pb.clock) idx++;
      if (idx !== pb.idx) loadFrame(idx);
      if (idx >= pb.frames.length - 1) pb.playing = false;
    }
    paintPlayback();
  }
  const pbSlider = document.getElementById("pb-slider");
  if (pbSlider) {
    pbSlider.addEventListener("input", () => {
      const idx = Number(pbSlider.value) || 0;
      state.playback.clock = tsMs(state.playback.frames[idx]);
      loadFrame(idx);
    });
  }

  function setView(mode) {
    if (!VIEWS.includes(mode)) return;
    state.view = mode;
    const app = document.getElementById("app");
    app.classList.remove("view-c2", "view-alt", "view-split");
    app.classList.add("view-" + mode);
    document.querySelectorAll("#view-switch [data-view]").forEach((btn) => {
      const on = btn.dataset.view === mode;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
    setText("st-view", "VY " + VIEW_LABEL[mode]);
    requestAnimationFrame(() => {
      map.resize();
      if (typeof resizeSweep === "function") resizeSweep();
      if (window.STVAlt) {
        window.STVAlt.resize();
        window.STVAlt.syncFromC2();
      }
    });
  }

  function cycleView() {
    const i = VIEWS.indexOf(state.view);
    setView(VIEWS[(i + 1) % VIEWS.length]);
  }

  document.querySelectorAll("#view-switch [data-view]").forEach((btn) => {
    btn.addEventListener("click", () => setView(btn.dataset.view));
  });

  const helpBtn = document.getElementById("help-btn");
  if (helpBtn) helpBtn.addEventListener("click", () => toggleHelp());
  const helpClose = document.getElementById("help-close");
  if (helpClose) helpClose.addEventListener("click", () => setHelpOpen(false));
  const helpRoot = document.getElementById("help");
  if (helpRoot) {
    helpRoot.addEventListener("click", (e) => {
      if (e.target === helpRoot) setHelpOpen(false);
    });
  }

  window.addEventListener("resize", () => {
    map.resize();
    if (window.STVAlt) window.STVAlt.resize();
  });

  window.STV = { VIEWS, VIEW_LABEL, map, state, home, setView, cycleView, setRange, ACTIONS, runAction, setControlsOpen };
  window.dispatchEvent(new Event("stv:ready"));
})();

/* Störningsverket C2 display — keyboard-first, dark-only, no official insignia. */
(() => {
  const PRESETS = [5, 20, 50, 100, 200, 500];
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
    const h = typeof ringCenter === "function" ? ringCenter() : home();
    const feats = (state.config?.zoom_presets_km || PRESETS).map((km) => ({
      type: "Feature",
      properties: { km, active: km === state.zoomKm },
      geometry: { type: "Polygon", coordinates: [circle(h.lon, h.lat, km)] },
    }));
    map.getSource("rings").setData({ type: "FeatureCollection", features: feats });
    if (map.getSource("home")) {
      map.getSource("home").setData({
        type: "FeatureCollection",
        features: [{ type: "Feature", properties: { name: home().name }, geometry: { type: "Point", coordinates: [home().lon, home().lat] } }],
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

  /* ---- Aircraft silhouettes per type class (like ADSBexchange), drawn once on a canvas.
     Dark fill + radar-colour outline; green = normal, orange = GNSS-degraded. ---- */
  const AC_ICON_CLASSES = ["heavy", "jet", "bizjet", "prop", "heli", "glider", "uav", "mil", "ground", "unknown"];
  const AC_ICON_STATES = { n: "#7cff6b", d: "#ff7a18" };
  const AC_ICON_PX = 40;
  function acIconPath(ctx, kind) {
    // Shapes on a 40x40 box, nose up (north); MapLibre rotates by track.
    const P = (pts) => { ctx.beginPath(); pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); ctx.closePath(); };
    switch (kind) {
      case "heavy": // wide body, long swept wings, 4-engine feel
        P([[20, 2], [22.5, 6], [23, 15], [38, 24], [38, 27], [23, 22], [22.5, 31], [28, 35], [28, 37.5], [20, 35.5], [12, 37.5], [12, 35], [17.5, 31], [17, 22], [2, 27], [2, 24], [17, 15], [17.5, 6]]);
        break;
      case "jet": // narrow body
        P([[20, 3], [21.8, 7], [22, 15], [35, 23], [35, 25.5], [22, 21.5], [21.6, 30], [26, 33.5], [26, 35.5], [20, 34], [14, 35.5], [14, 33.5], [18.4, 30], [18, 21.5], [5, 25.5], [5, 23], [18, 15], [18.2, 7]]);
        break;
      case "bizjet": // small, rear engines, T-tail
        P([[20, 5], [21.4, 9], [21.6, 17], [31, 23], [31, 25], [21.6, 22], [22.8, 27], [22.4, 30], [26, 33], [26, 34.5], [20, 33.5], [14, 34.5], [14, 33], [17.6, 30], [17.2, 27], [18.4, 22], [9, 25], [9, 23], [18.4, 17], [18.6, 9]]);
        break;
      case "prop": // straight wings
        P([[20, 4], [21.5, 8], [21.5, 14], [36, 15], [36, 19], [21.5, 19.5], [21, 30], [26.5, 31], [26.5, 34], [20, 34], [13.5, 34], [13.5, 31], [19, 30], [18.5, 19.5], [4, 19], [4, 15], [18.5, 14], [18.5, 8]]);
        break;
      case "heli": // body + tail boom; rotor drawn as a separate stroke
        ctx.beginPath();
        ctx.ellipse(20, 17, 6, 8.5, 0, 0, Math.PI * 2);
        ctx.moveTo(21.2, 24.5); ctx.lineTo(21, 36); ctx.lineTo(25, 37.5); ctx.lineTo(25, 39); ctx.lineTo(15, 39); ctx.lineTo(15, 37.5); ctx.lineTo(19, 36); ctx.lineTo(18.8, 24.5);
        ctx.closePath();
        break;
      case "glider": // very long thin wings
        P([[20, 6], [21, 9], [21, 16], [39, 17.5], [39, 19.5], [21, 19.5], [20.7, 31], [24, 32], [24, 33.5], [16, 33.5], [16, 32], [19.3, 31], [19, 19.5], [1, 19.5], [1, 17.5], [19, 16], [19, 9]]);
        break;
      case "uav": // X-frame drone
        ctx.beginPath();
        ctx.moveTo(20, 13); ctx.lineTo(27, 7); ctx.lineTo(30, 10); ctx.lineTo(24, 17); ctx.lineTo(24, 23); ctx.lineTo(30, 30);
        ctx.lineTo(27, 33); ctx.lineTo(20, 27); ctx.lineTo(13, 33); ctx.lineTo(10, 30); ctx.lineTo(16, 23); ctx.lineTo(16, 17);
        ctx.lineTo(10, 10); ctx.lineTo(13, 7); ctx.closePath();
        break;
      case "mil": // delta fighter
        P([[20, 2], [21.6, 9], [22, 16], [34, 30], [34, 32.5], [22.5, 29], [23.5, 35], [20, 34], [16.5, 35], [17.5, 29], [6, 32.5], [6, 30], [18, 16], [18.4, 9]]);
        break;
      case "ground": // vehicle box
        P([[14, 10], [26, 10], [26, 30], [14, 30]]);
        break;
      default: // unknown: diamond with a nose tick
        P([[20, 6], [29, 20], [20, 34], [11, 20]]);
    }
  }
  function addAircraftIcons() {
    const dpr = 2;
    for (const kind of AC_ICON_CLASSES) {
      for (const [st, color] of Object.entries(AC_ICON_STATES)) {
        const c = document.createElement("canvas");
        c.width = c.height = AC_ICON_PX * dpr;
        const g = c.getContext("2d");
        g.scale(dpr, dpr);
        g.lineJoin = "round";
        acIconPath(g, kind);
        g.fillStyle = st === "d" ? "rgba(70,30,6,0.92)" : "rgba(10,28,14,0.92)";
        g.fill();
        g.strokeStyle = color;
        g.lineWidth = 1.6;
        g.stroke();
        if (kind === "heli") {
          g.beginPath();
          g.moveTo(6, 6); g.lineTo(34, 28); g.moveTo(34, 6); g.lineTo(6, 28);
          g.lineWidth = 1.4;
          g.stroke();
        }
        const img = g.getImageData(0, 0, c.width, c.height);
        const name = `ac-${kind}-${st}`;
        if (!map.hasImage(name)) map.addImage(name, { width: c.width, height: c.height, data: img.data }, { pixelRatio: dpr });
      }
    }
  }
  // "zoom" may only be the input of a top-level interpolate, so the degraded (larger) size is its own curve.
  const acIconSize = (k) => ["interpolate", ["linear"], ["zoom"], 4, 0.32 * k, 7, 0.46 * k, 10, 0.62 * k, 13, 0.8 * k];
  function acSymbolLayer(id, state, extraFilter) {
    return {
      id,
      type: "symbol",
      source: "aircraft",
      filter: extraFilter,
      layout: {
        "icon-image": ["concat", "ac-", ["coalesce", ["get", "icon"], "unknown"], "-", state],
        "icon-size": acIconSize(state === "d" ? 1.15 : 1),
        "icon-rotate": ["coalesce", ["get", "track"], 0],
        "icon-rotation-alignment": "map",
        "icon-allow-overlap": true,
        "icon-ignore-placement": true,
      },
    };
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
    addAircraftIcons();
    map.addLayer(acSymbolLayer("ac-dot", "n", ["!=", ["get", "degraded"], 1]));
    map.addLayer(acSymbolLayer("ac-deg", "d", ["==", ["get", "degraded"], 1]));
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
    const h = ringCenter();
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
      let cx = w / 2, cy = h / 2;
      if (state.ringMode !== "map" && state.config) {
        const hp = map.project([home().lon, home().lat]);
        cx = hp.x; cy = hp.y;
      }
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
    paintRingMode();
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
    ringTick();
    paintHover();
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
    const pinKey = (ac && ac.icao) || (alert && alert.icao);
    if (vs) state.hover = { kind: "vs", key: String(vs.mmsi), pinned: true };
    else if (pinKey && state.aircraft.some((a) => String(a.icao) === String(pinKey))) state.hover = { kind: "ac", key: String(pinKey), pinned: true };
    else if (state.hover && state.hover.pinned) state.hover = null;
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

  /* ---- Hover / tap info card for aircraft and vessels (painted on the shared tick) ---- */
  const HOVER_LAYERS = ["ac-deg", "ac-dot", "vs-dot"];
  function pickFeature(point, tol) {
    const layers = HOVER_LAYERS.filter((id) => map.getLayer(id) && map.getLayoutProperty(id, "visibility") !== "none");
    if (!layers.length || !point) return null;
    const feats = map.queryRenderedFeatures([[point.x - tol, point.y - tol], [point.x + tol, point.y + tol]], { layers });
    let best = null, bestD = Infinity;
    for (const f of feats) {
      const c = f.geometry && f.geometry.coordinates;
      if (!c) continue;
      const p = map.project(c);
      const d = (p.x - point.x) ** 2 + (p.y - point.y) ** 2;
      if (d < bestD) { bestD = d; best = f; }
    }
    if (!best) return null;
    const isVs = best.layer.id === "vs-dot";
    return { kind: isVs ? "vs" : "ac", key: String(isVs ? best.properties.mmsi : best.properties.icao) };
  }
  function hoverRecord(h) {
    if (!h) return null;
    if (h.kind === "ac") return state.aircraft.find((a) => String(a.icao) === h.key) || null;
    return state.vessels.find((v) => String(v.mmsi) === h.key) || null;
  }
  const fmtNum = (v, d = 0) => (v == null || v === "" || Number.isNaN(Number(v)) ? null : Number(v).toFixed(d));
  function row(k, v) {
    return v == null || v === "" ? "" : `<span>${k}</span><span>${escapeHtml(String(v))}</span>`;
  }
  function hoverHtml(h, r) {
    if (h.kind === "ac") {
      const title = r.flight || r.reg || (r.icao || "").toUpperCase();
      const alt = r.alt_baro == null ? null : Number(r.alt_baro) <= 0 ? "MARK" : `${Math.round(r.alt_baro)} ft`;
      const integ = r.nic == null && r.nac_p == null ? null : `${r.nic ?? "—"} / ${r.nac_p ?? "—"}`;
      return `<div class="hc-head"><span class="hc-tag">FLYG</span><span class="hc-title">${escapeHtml(title)}</span>${r.degraded ? '<span class="hc-warn">GNSS-STÖRD</span>' : ""}</div>
        <div class="hc-type">${escapeHtml(r.type_label || "Okänd typ")}</div>
        <div class="kv">${row("REG", r.reg)}${row("ANROP", r.flight)}${row("OPERATÖR", r.operator)}${row("ICAO", (r.icao || "").toUpperCase())}${row("HÖJD", alt)}${row("FART", fmtNum(r.gs) && fmtNum(r.gs) + " kt")}${row("KURS", fmtNum(r.track) && fmtNum(r.track).padStart(3, "0") + "°")}${row("SQUAWK", r.squawk)}${row("NIC/NACP", integ)}${row("KÄLLA", r.source)}</div>`;
    }
    const title = r.name || r.mmsi;
    return `<div class="hc-head"><span class="hc-tag vs">FARTYG</span><span class="hc-title">${escapeHtml(String(title))}</span></div>
      <div class="hc-type">${escapeHtml(r.ship_type_label || "Okänd fartygstyp")}</div>
      <div class="kv">${row("MMSI", r.mmsi)}${row("FLAGGA", r.flag)}${row("ANROP", r.callsign)}${row("IMO", r.imo)}${row("FART", fmtNum(r.sog, 1) && fmtNum(r.sog, 1) + " kn")}${row("KURS", fmtNum(r.cog) && fmtNum(r.cog).padStart(3, "0") + "°")}${row("DESTINATION", r.destination)}${row("KÄLLA", r.source)}</div>`;
  }
  const hoverEl = document.getElementById("hover-card");
  let hoverLastHtml = "", hoverLastPos = "";
  function paintHover() {
    if (!hoverEl) return;
    if (state.hoverDirty && !(state.hover && state.hover.pinned)) {
      state.hover = state.hoverPoint ? pickFeature(state.hoverPoint, 6) : null;
      state.hoverDirty = false;
    }
    const h = state.hover;
    const r = hoverRecord(h);
    if (!h || !r || state.view === "alt") {
      if (hoverLastHtml) { hoverEl.classList.add("hidden"); hoverLastHtml = ""; hoverLastPos = ""; }
      return;
    }
    const html = hoverHtml(h, r) + (h.pinned ? '<div class="hc-foot">Esc eller tryck på kartan stänger</div>' : "");
    if (html !== hoverLastHtml) {
      hoverEl.innerHTML = html;
      hoverEl.classList.remove("hidden");
      hoverEl.classList.toggle("pinned", !!h.pinned);
      hoverLastHtml = html;
    }
    const p = map.project([r._lng, r._lat]);
    const pane = map.getContainer();
    const w = hoverEl.offsetWidth || 240, hh = hoverEl.offsetHeight || 160;
    let x = Math.round(p.x + 16), y = Math.round(p.y + 16);
    if (x + w > pane.clientWidth - 6) x = Math.round(p.x - w - 16);
    if (y + hh > pane.clientHeight - 6) y = Math.round(p.y - hh - 16);
    x = Math.max(4, x); y = Math.max(4, y);
    const pos = `translate(${x}px, ${y}px)`;
    if (pos !== hoverLastPos) { hoverEl.style.transform = pos; hoverLastPos = pos; }
  }
  map.on("mousemove", (e) => { state.hoverPoint = e.point; state.hoverDirty = true; });
  map.getCanvas().addEventListener("mouseleave", () => { state.hoverPoint = null; state.hoverDirty = true; });
  map.on("click", (e) => {
    // Tap / click: pin the card (touch has no hover). Tap on empty map closes it.
    const f = pickFeature(e.point, 14);
    if (f) state.hover = { ...f, pinned: true };
    else if (state.hover && state.hover.pinned) state.hover = null;
    state.hoverDirty = false;
  });
  map.on("mouseenter", "ac-dot", () => { map.getCanvas().style.cursor = "pointer"; });
  map.on("mouseenter", "ac-deg", () => { map.getCanvas().style.cursor = "pointer"; });
  map.on("mouseenter", "vs-dot", () => { map.getCanvas().style.cursor = "pointer"; });
  ["ac-dot", "ac-deg", "vs-dot"].forEach((id) => map.on("mouseleave", id, () => { map.getCanvas().style.cursor = ""; }));

  /* ---- Ring centre: fixed on home (HEM) or following the map centre (KARTA) ---- */
  const RING_KEY = "stv.ring.mode";
  state.ringMode = (() => { try { return window.localStorage.getItem(RING_KEY) === "map" ? "map" : "home"; } catch (_) { return "home"; } })();
  function ringCenter() {
    if (state.ringMode === "map") {
      const c = map.getCenter();
      return { lat: c.lat, lon: c.lng, name: "KARTA" };
    }
    return home();
  }
  function setRingMode(mode) {
    state.ringMode = mode === "map" ? "map" : "home";
    try { window.localStorage.setItem(RING_KEY, state.ringMode); } catch (_) { /* private mode */ }
    state.ringSig = "";
    updateRings();
    paintRingMode();
  }
  function paintRingMode() {
    setText("st-ring", state.ringMode === "map" ? "RING KARTA" : "RING HEM");
    setText("home-label-k", state.ringMode === "map" ? "MITT" : "HEM");
    setText("home-label", state.ringMode === "map" ? "KARTA" : (home().name || "FOTSKAL").toUpperCase());
  }
  function ringTick() {
    if (state.ringMode !== "map") return;
    const c = map.getCenter();
    const sig = c.lat.toFixed(4) + "," + c.lng.toFixed(4);
    if (sig !== state.ringSig) { state.ringSig = sig; updateRings(); }
  }

  /* ---- Whole-region view (coverage box from config.yaml) ---- */
  function regionView() {
    const b = state.config?.coverage?.bbox;
    if (!b) return;
    state.zoomKm = "region";
    setText("range-readout", "R REGION");
    map.fitBounds([[b[0][1], b[0][0]], [b[1][1], b[1][0]]], { padding: 24, duration: 400 });
    updateRings();
  }

  /* ---- SÄTT HEM: change home in the app (saved to config.yaml, applied at once) ---- */
  const homeDlg = document.getElementById("home-dlg");
  const ctxMenu = document.getElementById("ctx-menu");
  state.homeDlg = false;
  const fmtDeg = (v) => (v == null || Number.isNaN(Number(v)) ? "" : Number(v).toFixed(5));
  const parseDeg = (v) => Number(String(v || "").trim().replace(",", "."));
  function homeDlgSet(name, lat, lon) {
    document.getElementById("home-name").value = name || "";
    document.getElementById("home-lat").value = fmtDeg(lat);
    document.getElementById("home-lon").value = fmtDeg(lon);
  }
  async function openHomeDialog(pre) {
    closeCtxMenu();
    const h = home();
    homeDlgSet(pre ? (pre.name || "") : h.name, pre ? pre.lat : h.lat, pre ? pre.lon : h.lon);
    setText("home-err", "");
    setText("home-now", `NU: ${(h.name || "").toUpperCase()}  ${fmtDeg(h.lat)} N  ${fmtDeg(h.lon)} E`);
    state.homeDlg = true;
    homeDlg.classList.remove("hidden");
    homeDlg.setAttribute("aria-hidden", "false");
    requestAnimationFrame(() => { const el = document.getElementById(pre ? "home-name" : "home-lat"); el.focus(); el.select(); });
    try {
      const info = await (await fetch("/api/home")).json();
      setText("home-path", "Sparas i " + info.config_path);
    } catch (_) { setText("home-path", ""); }
  }
  function closeHomeDialog() {
    state.homeDlg = false;
    homeDlg.classList.add("hidden");
    homeDlg.setAttribute("aria-hidden", "true");
  }
  async function postHome(body) {
    setText("home-err", "SPARAR …");
    try {
      const r = await fetch("/api/home", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const j = await r.json();
      if (!j.ok) { setText("home-err", j.error || "Kunde inte spara."); return false; }
      applyNewHome(j.config);
      return true;
    } catch (err) {
      setText("home-err", "Kunde inte nå servern: " + err);
      return false;
    }
  }
  function applyNewHome(cfg) {
    state.config = cfg;
    state.ringSig = "";
    paintRingMode();
    setText("home-label", state.ringMode === "map" ? "KARTA" : (home().name || "HEM").toUpperCase());
    if (state.zoomKm === "region") updateRings(); else setRange(state.zoomKm, { jump: false });
    refresh();
  }
  async function saveHomeFromDialog(e) {
    if (e) e.preventDefault();
    const lat = parseDeg(document.getElementById("home-lat").value);
    const lon = parseDeg(document.getElementById("home-lon").value);
    const name = document.getElementById("home-name").value;
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) { setText("home-err", "Skriv latitud och longitud i decimalgrader, t.ex. 57.70 och 12.40."); return; }
    if (await postHome({ name, lat, lon })) closeHomeDialog();
  }
  async function resetHome() {
    if (await postHome({ reset: true })) closeHomeDialog();
  }
  if (homeDlg) {
    document.getElementById("home-form").addEventListener("submit", saveHomeFromDialog);
    document.getElementById("home-cancel").addEventListener("click", closeHomeDialog);
    document.getElementById("home-close").addEventListener("click", closeHomeDialog);
    document.getElementById("home-reset").addEventListener("click", resetHome);
    document.getElementById("home-center").addEventListener("click", () => {
      const c = state.view === "alt" && window.STVAlt && window.STVAlt.getMap() ? window.STVAlt.getMap().getCenter() : map.getCenter();
      homeDlgSet(document.getElementById("home-name").value, c.lat, c.lng);
    });
    homeDlg.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeHomeDialog(); }
    });
    homeDlg.addEventListener("mousedown", (e) => { if (e.target === homeDlg) closeHomeDialog(); });
  }

  // Right-click (mouse) or long-press (touch) on a map: small menu "SÄTT HEM HÄR".
  let ctxAt = null;
  function openCtxMenu(clientX, clientY, lat, lon) {
    if (!ctxMenu) return;
    ctxAt = { lat, lon };
    setText("ctx-coord", `${fmtDeg(lat)} N  ${fmtDeg(lon)} E`);
    ctxMenu.classList.remove("hidden");
    const w = ctxMenu.offsetWidth || 200, h = ctxMenu.offsetHeight || 60;
    const x = Math.min(clientX, window.innerWidth - w - 6), y = Math.min(clientY, window.innerHeight - h - 6);
    ctxMenu.style.transform = `translate(${Math.max(4, x)}px, ${Math.max(4, y)}px)`;
    const btn = ctxMenu.querySelector("button");
    if (btn) btn.focus();
  }
  function closeCtxMenu() { if (ctxMenu) ctxMenu.classList.add("hidden"); }
  if (ctxMenu) {
    ctxMenu.querySelector('[data-ctx="home-here"]').addEventListener("click", () => { if (ctxAt) openHomeDialog({ name: "", lat: ctxAt.lat, lon: ctxAt.lon }); });
    ctxMenu.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); closeCtxMenu(); } });
    window.addEventListener("mousedown", (e) => { if (!ctxMenu.contains(e.target)) closeCtxMenu(); }, true);
  }
  map.on("contextmenu", (e) => {
    if (e.originalEvent) e.originalEvent.preventDefault();
    const oe = e.originalEvent || {};
    const t = oe.touches && oe.touches[0];
    openCtxMenu(t ? t.clientX : oe.clientX, t ? t.clientY : oe.clientY, e.lngLat.lat, e.lngLat.lng);
  });
  // Long-press on touch screens (MapLibre has no touch contextmenu).
  (function longPress() {
    const el = map.getCanvasContainer();
    let timer = null, start = null;
    const clear = () => { if (timer) clearTimeout(timer); timer = null; };
    el.addEventListener("touchstart", (e) => {
      if (e.touches.length !== 1) { clear(); return; }
      const t = e.touches[0];
      start = { x: t.clientX, y: t.clientY };
      clear();
      timer = setTimeout(() => {
        const r = el.getBoundingClientRect();
        const ll = map.unproject([start.x - r.left, start.y - r.top]);
        openCtxMenu(start.x, start.y, ll.lat, ll.lng);
      }, 650);
    }, { passive: true });
    el.addEventListener("touchmove", (e) => {
      const t = e.touches[0];
      if (start && t && Math.hypot(t.clientX - start.x, t.clientY - start.y) > 10) clear();
    }, { passive: true });
    el.addEventListener("touchend", clear, { passive: true });
    el.addEventListener("touchcancel", clear, { passive: true });
  })();

  /* ---- Actions: one registry shared by the keyboard and the REGLAGE panel ---- */
  function zoomPreset(n) {
    const presets = state.config?.zoom_presets_km || PRESETS;
    // An older config.yaml may list only five presets; fall back to the built-in 500 km.
    const km = presets[n - 1] || PRESETS[n - 1];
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
    if (state.hover && state.hover.pinned) { state.hover = null; return; }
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
    "zoom-6": () => zoomPreset(6),
    "zoom-region": () => regionView(),
    "ring-mode": () => setRingMode(state.ringMode === "map" ? "home" : "map"),
    "zoom-in": () => map.zoomTo(map.getZoom() + 0.4),
    "zoom-out": () => map.zoomTo(map.getZoom() - 0.4),
    "home": () => (state.zoomKm === "region" ? setRange(500, { jump: false }) : setRange(state.zoomKm, { jump: false })),
    "home-set": () => openHomeDialog(null),
    "home-reset": () => resetHome(),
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
    "1": "zoom-1", "2": "zoom-2", "3": "zoom-3", "4": "zoom-4", "5": "zoom-5", "6": "zoom-6", "7": "zoom-region", "c": "ring-mode",
    "+": "zoom-in", "=": "zoom-in", "-": "zoom-out", "_": "zoom-out",
    "h": "home",
    "ArrowLeft": "pan-left", "a": "pan-left", "ArrowRight": "pan-right", "d": "pan-right",
    "ArrowUp": "pan-up", "w": "pan-up", "ArrowDown": "pan-down", "s": "pan-down",
    "v": "view-cycle",
    "q": "layer-aircraft", "f": "layer-vessels", "x": "layer-hex", "r": "layer-rings",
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
    if (k === "h" && e.shiftKey) return "home-set";
    if (k === "Tab" && e.shiftKey) return "alert-prev";
    if (state.playback.active) {
      if (PB_KEYMAP[k]) return PB_KEYMAP[k];
      if (k === "i") return null; // no live ingest while reviewing history
    }
    return KEYMAP[k] || null;
  }
  const NO_PREVENT = new Set(["zoom-1", "zoom-2", "zoom-3", "zoom-4", "zoom-5", "zoom-6", "zoom-region", "zoom-in", "zoom-out", "home", "alert-detail", "alert-close"]);

  window.addEventListener("keydown", (e) => {
    if (state.homeDlg) return; // the SÄTT HEM dialog handles its own keys (Esc, Enter)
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
      case "zoom-region": return state.zoomKm === "region";
      case "ring-mode": return state.ringMode === "map";
      case "zoom-1": case "zoom-2": case "zoom-3": case "zoom-4": case "zoom-5": case "zoom-6": {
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
    setText("ctl-ring-label", state.ringMode === "map" ? "RINGCENTRUM: KARTA" : "RINGCENTRUM: HEM");
    setText("ctl-home-label", "SÄTT HEM (NU: " + String(home().name || "").toUpperCase() + ")");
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

  window.STV = { VIEWS, VIEW_LABEL, map, state, home, setView, cycleView, setRange, ACTIONS, runAction, setControlsOpen, hoverHtml, setRingMode, regionView, openHomeDialog, openCtxMenu };
  window.dispatchEvent(new Event("stv:ready"));
})();

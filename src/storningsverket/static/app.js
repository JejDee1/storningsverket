/* Störningsverket C2 display — keyboard-first, dark-only, no official insignia. */
/* whole device pixels for placed panels: fractional offsets blur text at 125/150 % scaling */
function snapPx(v) { const d = window.devicePixelRatio || 1; return Math.round(v * d) / d; }
(() => {
  // Benämningar (pejlplats, sensor, sensorplats) kommer från terms.js – ändras där.
  const TERMS = window.STV_TERMS || { place: "PEJLPLATS", placeLc: "pejlplats", placeDef: "pejlplatsen", sensor: "SENSOR", sensorLc: "sensor", sensors: "SENSORER", sensorsLc: "sensorer", sensorPlace: "SENSORPLATS", sensorPlaceLc: "sensorplats" };
  const PRESETS = [5, 20, 50, 100, 200, 500];
  const VIEWS = ["c2", "alt", "split"];
  const VIEW_LABEL = { c2: "C2", alt: "RUTNÄT", split: "DELAD" };
  const state = {
    config: null,
    zoomKm: 50,
    view: "c2",
    layers: { tracks: true, hex: true, aircraft: true, vessels: true, rings: true, grid: true, alerts: true, spoof: true, heat: true },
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
    if (el.parentElement && el.parentElement.id === "status-bar" && el.id !== "st-hint") return setStatusCell(el, next);
    if (el.textContent !== next) el.textContent = next;
  }
  /* Bottenlisten: "ETIKETT värde" -> etikettrad + värderad. Långa värden kortas vid hela ord
     (aldrig mitt i ett ord); hela texten finns i title och i DEBUG. */
  const SB_LABEL2 = { "st-owner": 1 };
  function shortStatus(id, value) {
    if (id === "st-feed") {
      const parts = value.split("+");
      const own = parts.slice(1).join("+");
      const n = own ? (own.split(":")[1] || own).split("/").filter(Boolean).length : 0;
      return parts[0] + (n ? " +" + n + " EGNA" : "");
    }
    if (id === "st-heat") return value.split("·")[0].replace(/KM²/g, "km²").trim();
    if (id === "st-health") return value.split("·")[0].trim();
    if (id === "st-alert") return value.replace(/\s+P1/, " · P1");
    if (id === "st-layers") {
      const w = value.split(/\s+/).filter(Boolean);
      return w.length > 3 ? w.slice(0, 3).join(" ") + " +" + (w.length - 3) : value;
    }
    const max = 18;
    if (value.length <= max) return value;
    const w = value.split(/\s+/);
    let out = "";
    for (const x of w) { if ((out + " " + x).trim().length > max - 2) break; out = (out + " " + x).trim(); }
    return (out || w[0]) + " …";
  }
  const statusFull = {};
  function setStatusCell(el, text) {
    if (el.dataset.raw === text) return;
    el.dataset.raw = text;
    statusFull[el.id] = text;
    if (!el.dataset.baseTitle) el.dataset.baseTitle = el.getAttribute("title") || "";
    if (!text) { el.textContent = ""; el.classList.remove("sb-cell"); return; }
    const words = text.split(/\s+/);
    const nl = SB_LABEL2[el.id] || 1;
    const label = words.slice(0, nl).join(" ");
    const value = words.slice(nl).join(" ") || "–";
    const short = shortStatus(el.id, value);
    el.classList.add("sb-cell");
    el.innerHTML = "";
    const l = document.createElement("span"); l.className = "sb-l"; l.textContent = label;
    const v = document.createElement("span"); v.className = "sb-v"; v.textContent = short;
    el.append(l, v);
    el.title = (el.dataset.baseTitle ? el.dataset.baseTitle + "\n" : "") + text;
    fitStatusSoon();
  }
  // Lowest priority first: hidden one by one while the bar does not fit.
  const SB_DROP = ["st-hint", "st-layers", "st-ring", "st-owner", "st-xs", "st-upd", "st-vs", "st-view", "st-deg"];
  let sbRaf = 0;
  function fitStatusSoon() { if (!sbRaf) sbRaf = requestAnimationFrame(() => { sbRaf = 0; fitStatus(); }); }
  function fitStatus() {
    const bar = document.getElementById("status-bar");
    if (!bar) return;
    SB_DROP.forEach((id) => { const e = document.getElementById(id); if (e) e.classList.remove("sb-hidden"); });
    for (const id of SB_DROP) {
      if (bar.scrollWidth <= bar.clientWidth + 1) break;
      const e = document.getElementById(id);
      if (e) e.classList.add("sb-hidden");
    }
  }
  window.addEventListener("resize", fitStatusSoon);
  function setClass(id, cls) {
    const el = typeof id === "string" ? document.getElementById(id) : id;
    if (!el) return;
    // keep the status-bar layout classes (sb-cell, sb-hidden, st-click, pb)
    const keep = [...el.classList].filter((c) => c.startsWith("sb-") || c === "st-click" || c === "pb");
    const next = [cls || ""].concat(keep).join(" ").trim();
    if (el.className !== next) el.className = next;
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

  /* ---- Civil / militär / statlig: filter on the aircraft layers (J cycles) ---- */
  const OWNER_FILTERS = ["all", "mil", "gov", "civ"];
  const OWNER_FILTER_TXT = { all: "ALLA", mil: "MILITÄRA", gov: "STATLIGA", civ: "CIVILA" };
  state.ownerFilter = (() => { try { const v = localStorage.getItem("stv.owner.filter"); return OWNER_FILTERS.includes(v) ? v : "all"; } catch (_) { return "all"; } })();
  function ownerPass(a) { return state.ownerFilter === "all" || (a.owner || "civ") === state.ownerFilter; }
  function applyOwnerFilter() {
    const own = state.ownerFilter === "all" ? null : ["==", ["coalesce", ["get", "owner"], "civ"], state.ownerFilter];
    const f = (base) => (own ? ["all", base, own] : base);
    if (map.getLayer("ac-dot")) map.setFilter("ac-dot", f(["!=", ["get", "degraded"], 1]));
    if (map.getLayer("ac-deg")) map.setFilter("ac-deg", f(["==", ["get", "degraded"], 1]));
    if (map.getLayer("ac-lbl")) map.setFilter("ac-lbl", own);
    setText("st-owner", "VISA " + OWNER_FILTER_TXT[state.ownerFilter]);
    setClass("st-owner", state.ownerFilter === "all" ? "" : "warn");
    setText("ctl-owner-label", "VISA: " + OWNER_FILTER_TXT[state.ownerFilter]);
  }
  function cycleOwnerFilter() {
    state.ownerFilter = OWNER_FILTERS[(OWNER_FILTERS.indexOf(state.ownerFilter) + 1) % OWNER_FILTERS.length];
    try { localStorage.setItem("stv.owner.filter", state.ownerFilter); } catch (_) { /* private mode */ }
    applyOwnerFilter();
    window.dispatchEvent(new Event("stv:data"));
  }
  /* ---- v0.5.0 vessel-type filter (REGLAGE → FARTYGSTYPER, Shift+J cycles one type at a time) ---- */
  const VS_TYPES = ["cargo", "tanker", "passenger", "fishing", "tug", "hsc", "leisure", "authority", "military", "other", "unknown"];
  const VS_TYPE_TXT = { cargo: "LAST", tanker: "TANK", passenger: "PASSAGERARE", fishing: "FISKE", tug: "BOGSER/ARBETE", hsc: "SNABBGÅENDE",
    leisure: "SEGEL/FRITID", authority: "MYNDIGHET/SAR/LOTS", military: "MILITÄRA", other: "ÖVRIGA", unknown: "OKÄND TYP" };
  state.vsHidden = (() => { try { return new Set(JSON.parse(localStorage.getItem("stv.vs.hidden") || "[]").filter((t) => VS_TYPES.includes(t))); } catch (_) { return new Set(); } })();
  function vsTypeFilter() {
    return state.vsHidden.size ? ["!", ["in", ["coalesce", ["get", "vclass"], "unknown"], ["literal", [...state.vsHidden]]]] : null;
  }
  function applyVesselFilter() {
    const f = vsTypeFilter();
    for (const id of ["vs-dot", "vs-vec", "vs-lbl"]) if (map.getLayer(id)) map.setFilter(id, f);
    const shown = VS_TYPES.filter((t) => !state.vsHidden.has(t));
    const txt = shown.length === VS_TYPES.length ? "ALLA" : shown.length === 1 ? VS_TYPE_TXT[shown[0]] : shown.length + "/" + VS_TYPES.length + " TYPER";
    setText("ctl-vstype-label", "FARTYG: " + txt);
    try { localStorage.setItem("stv.vs.hidden", JSON.stringify([...state.vsHidden])); } catch (_) { /* private mode */ }
  }
  function toggleVesselType(t) {
    if (state.vsHidden.has(t)) state.vsHidden.delete(t); else state.vsHidden.add(t);
    applyVesselFilter();
  }
  function cycleVesselType() {
    // ALLA → only LAST → only TANK → … → ALLA
    const shown = VS_TYPES.filter((t) => !state.vsHidden.has(t));
    let next = null;
    if (shown.length === 1) next = VS_TYPES[VS_TYPES.indexOf(shown[0]) + 1] || null;
    else if (shown.length === VS_TYPES.length) next = VS_TYPES[0];
    state.vsHidden = new Set(next ? VS_TYPES.filter((t) => t !== next) : []);
    applyVesselFilter();
  }
  /* ---- v0.5.0 name labels for aircraft (callsign/reg) and vessels (name), Shift+N ---- */
  state.labels = (() => { try { return localStorage.getItem("stv.labels") === "1"; } catch (_) { return false; } })();
  function toggleLabels() {
    state.labels = !state.labels;
    try { localStorage.setItem("stv.labels", state.labels ? "1" : "0"); } catch (_) { /* private mode */ }
    applyLayerVisibility();
  }
  function applyLayerVisibility() {
    const set = (id, on) => {
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
    };
    set("hex-fill", state.layers.hex);
    set("hex-line", state.layers.hex);
    set("tracks-line", state.layers.tracks);
    set("ac-dot", state.layers.aircraft);
    set("ac-deg", state.layers.aircraft);
    set("sensor-pt", true);
    set("sensor-lbl", true);
    applyOwnerFilter();
    set("vs-dot", state.layers.vessels);
    set("vs-vec", state.layers.vessels);
    set("ac-lbl", state.layers.aircraft && state.labels);
    set("vs-lbl", state.layers.vessels && state.labels);
    applyVesselFilter();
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
    setText("st-layers", "LAGER " + on.join(" "));
  }

  /* ---- Aircraft silhouettes per type class (vector shapes in acicons.js).
     Each icon is rasterised once per size bucket at exactly its display size × screen density,
     so MapLibre never scales a bitmap (no jagged or blurry edges at any zoom / on HiDPI).
     Outline: green normal, orange GNSS-degraded; military / government have their own colours. ---- */
  const ICONS = window.STV_ICONS;
  const AC_ICON_CLASSES = ICONS.CLASSES;
  const AC_SIZES = { s: 15, m: 21, l: 28 }; // css px per zoom bucket (degraded: +20 %)
  const AC_ZOOM_STEPS = [6.5, 9.5];
  /* ---- Ship symbols (v0.4.0 round 4): a hull pointing along true heading (else COG), a round symbol
     when stopped (< 0.5 kn) or without course; colour by AIS ship type. Rasterised per zoom bucket at
     display size × density like the aircraft, so edges stay sharp. ---- */
  const VS_COLORS = {
    cargo: "#58d06a", tanker: "#ff5c5c", passenger: "#4f8dff", fishing: "#ff9a3c", tug: "#3de0e8",
    hsc: "#f2e04a", leisure: "#d67cff", authority: "#ffffff", military: "#ff5fb4", other: "#a3b3ad", unknown: "#7f8c87",
  };
  const VS_SIZES = { s: 11, m: 15, l: 20, x: 26 }; // hull length in css px per zoom bucket
  const VS_ZOOM_STEPS = [6.5, 9.5, 12];
  function drawVessel(g, shape, color, px, dpr) {
    g.save();
    g.scale(dpr, dpr);
    g.lineJoin = "round";
    g.lineWidth = px >= 15 ? 1.4 : 1.1;
    g.strokeStyle = "#050807";
    g.fillStyle = color;
    const c = px / 2;
    if (shape === "ship") {
      const w = px * 0.36, top = 1, bot = px - 1.5;
      g.beginPath();
      g.moveTo(c, top);                       // bow
      g.quadraticCurveTo(c + w, top + px * 0.3, c + w * 0.92, bot - px * 0.08);
      g.lineTo(c + w * 0.7, bot);             // square-ish stern
      g.lineTo(c - w * 0.7, bot);
      g.lineTo(c - w * 0.92, bot - px * 0.08);
      g.quadraticCurveTo(c - w, top + px * 0.3, c, top);
      g.closePath();
      g.fill();
      g.stroke();
      g.beginPath();                          // bridge mark: shows bow vs stern at small sizes
      g.fillStyle = "rgba(5,8,7,0.55)";
      g.fillRect(c - w * 0.45, bot - px * 0.3, w * 0.9, px * 0.1);
    } else {
      const r = px * 0.26;
      g.beginPath();
      g.arc(c, c, r, 0, Math.PI * 2);
      g.fill();
      g.stroke();
    }
    g.restore();
  }
  function addVesselIcons() {
    const dpr = Math.max(2, Math.ceil(window.devicePixelRatio || 1));
    for (const [cls, color] of Object.entries(VS_COLORS)) {
      for (const shape of ["ship", "stop"]) {
        for (const [sz, px] of Object.entries(VS_SIZES)) {
          const cv = document.createElement("canvas");
          cv.width = cv.height = px * dpr;
          const g = cv.getContext("2d");
          drawVessel(g, shape, color, px, dpr);
          const name = `vs-${shape}-${cls}-${sz}`;
          if (!map.hasImage(name)) map.addImage(name, { width: cv.width, height: cv.height, data: g.getImageData(0, 0, cv.width, cv.height).data }, { pixelRatio: dpr });
        }
      }
    }
  }
  const vsImage = (sz) => ["concat", "vs-", ["case", ["==", ["get", "moving"], true], "ship", "stop"], "-",
    ["match", ["get", "vclass"], Object.keys(VS_COLORS), ["get", "vclass"], "unknown"], "-", sz];
  /* Course/speed vector: where the vessel will be in 6 minutes at its SOG along COG (heading if no COG). */
  const VS_VEC_MIN = 6;
  function vesselVectors(fc) {
    const out = [];
    for (const f of (fc && fc.features) || []) {
      const p = f.properties || {};
      if (!p.moving) continue;
      const sog = Number(p.sog);
      const crs = p.cog != null && Number(p.cog) >= 0 && Number(p.cog) < 360 ? Number(p.cog) : Number(p.rot);
      if (!(sog >= 1) || !Number.isFinite(crs)) continue;
      const [lon, lat] = f.geometry.coordinates;
      const dm = Math.min(sog, 60) * 1852 * (VS_VEC_MIN / 60);
      const br = (crs * Math.PI) / 180;
      const dLat = (dm * Math.cos(br)) / 111320;
      const dLon = (dm * Math.sin(br)) / (111320 * Math.max(0.05, Math.cos((lat * Math.PI) / 180)));
      out.push({ type: "Feature", properties: { vclass: p.vclass || "unknown" }, geometry: { type: "LineString", coordinates: [[lon, lat], [lon + dLon, lat + dLat]] } });
    }
    return { type: "FeatureCollection", features: out };
  }
  function setVessels(fc) {
    if (map.getSource("vessels")) map.getSource("vessels").setData(fc);
    if (map.getSource("vessel-vec")) map.getSource("vessel-vec").setData(vesselVectors(fc));
  }
  function addAircraftIcons() {
    const dpr = Math.max(2, Math.ceil(window.devicePixelRatio || 1));
    for (const kind of AC_ICON_CLASSES) {
      for (const st of ["n", "d"]) {
        for (const owner of ["civ", "mil", "gov"]) {
          for (const [sz, base] of Object.entries(AC_SIZES)) {
            const px = Math.round(base * (st === "d" ? 1.2 : 1));
            const c = document.createElement("canvas");
            c.width = c.height = px * dpr;
            const g = c.getContext("2d");
            ICONS.draw(g, kind, st, owner, px, dpr);
            const name = `ac-${kind}-${st}-${owner}-${sz}`;
            if (!map.hasImage(name)) map.addImage(name, { width: c.width, height: c.height, data: g.getImageData(0, 0, c.width, c.height).data }, { pixelRatio: dpr });
          }
        }
      }
    }
  }
  /* v0.6.0 age fade: the API sends stale 0..1 (0 up to 60 s without a new position, 1 just before the
     target is removed: aircraft 120 s, ships 600/1200 s). Symbol and label fade together to 20 %. */
  const FADE_OPACITY = ["-", 1, ["*", 0.8, ["coalesce", ["get", "stale"], 0]]];
  const acImage = (st, sz) => ["concat", "ac-", ["coalesce", ["get", "icon"], "unknown"], "-", st, "-", ["coalesce", ["get", "owner"], "civ"], "-", sz];
  function acSymbolLayer(id, state, extraFilter) {
    return {
      id,
      type: "symbol",
      source: "aircraft",
      filter: extraFilter,
      layout: {
        // "zoom" only as the input of a top-level step: pick the bitmap drawn for that size
        "icon-image": ["step", ["zoom"], acImage(state, "s"), AC_ZOOM_STEPS[0], acImage(state, "m"), AC_ZOOM_STEPS[1], acImage(state, "l")],
        "icon-size": 1,
        "icon-rotate": ["coalesce", ["get", "track"], 0],
        "icon-rotation-alignment": "map",
        "icon-allow-overlap": true,
        "icon-ignore-placement": true,
      },
      // v0.5.0: no new position for 60–120 s → fades before it is removed
      paint: { "icon-opacity": FADE_OPACITY },
    };
  }

  /* ---- Sensors (own receivers): own marker + name label, hover card ---- */
  const SENSOR_COLOR = "#ffd84a";
  function sensorSvgPath() { return "M20,4L34,32L6,32Z M20,14L20,26 M14,22L26,22"; } // mast in a triangle
  function addSensorIcons() {
    const dpr = Math.max(2, Math.ceil(window.devicePixelRatio || 1));
    const px = 22;
    const c = document.createElement("canvas");
    c.width = c.height = px * dpr;
    const g = c.getContext("2d");
    g.setTransform((px * dpr) / 40, 0, 0, (px * dpr) / 40, 0, 0);
    g.lineJoin = "round"; g.lineCap = "round";
    g.fillStyle = "rgba(40,32,4,0.92)";
    g.fill(new Path2D("M20,4L34,32L6,32Z"));
    g.strokeStyle = SENSOR_COLOR; g.lineWidth = 2.6;
    g.stroke(new Path2D(sensorSvgPath()));
    if (!map.hasImage("sensor")) map.addImage("sensor", { width: c.width, height: c.height, data: g.getImageData(0, 0, c.width, c.height).data }, { pixelRatio: dpr });
  }
  // All sensors (also AV) for the map menu; markers for those that are on. Sensors at the same
  // place share one label ("Taket · Masten").
  function sensorLabels(list) {
    const groups = {};
    for (const x of list) { const k = `${Number(x.lat).toFixed(4)},${Number(x.lon).toFixed(4)}`; (groups[k] = groups[k] || []).push(x); }
    const lbl = {};
    for (const g of Object.values(groups)) g.forEach((x, i) => { lbl[x.id] = i === 0 ? g.map((y) => y.name || sensorTitle(y)).join(" · ") : ""; });
    return lbl;
  }
  function setSensors(list) {
    state.sensorList = list || [];
    state.sensors = state.sensorList.filter((x) => x.enabled !== false);
    const lbl = sensorLabels(state.sensors);
    const fc = { type: "FeatureCollection", features: state.sensors.map((x) => ({
      type: "Feature",
      properties: { id: x.id, label: lbl[x.id] },
      geometry: { type: "Point", coordinates: [x.lon, x.lat] },
    })) };
    if (map.getSource("sensors")) map.getSource("sensors").setData(fc);
  }
  map.on("load", () => {
    map.addSource("hexes", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("tracks", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("aircraft", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("rings", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("home", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("alerts", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("vessels", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("vessel-vec", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("heat", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("spoof", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("sensors", { type: "geojson", data: { type: "FeatureCollection", features: [] } });

    /* H3 hexes (v0.4.0 round 4): only disturbed cells (yellow/red) are drawn, on the finer grid
       (res 6, res 7 from zoom 8.5) with a thin outline. Healthy and insufficient cells are not drawn. */
    map.addLayer({
      id: "hex-fill",
      type: "fill",
      source: "hexes",
      filter: ["match", ["get", "band"], ["red", "yellow"], true, false],
      paint: {
        "fill-color": [
          "match", ["get", "band"],
          "red", "#ff7a18",
          "yellow", "#f5a623",
          "#2a6b3a",
        ],
        "fill-opacity": ["match", ["get", "band"], "red", 0.36, "yellow", 0.26, 0],
        "fill-antialias": false,
      },
    });
    map.addLayer({
      id: "hex-line",
      type: "line",
      source: "hexes",
      filter: ["match", ["get", "band"], ["red", "yellow"], true, false],
      paint: {
        "line-color": ["match", ["get", "band"], "red", "#ff7a18", "#f5a623"],
        "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.4, 8, 0.8],
        "line-opacity": 0.7,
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
    addSensorIcons();
    map.addLayer(acSymbolLayer("ac-dot", "n", ["!=", ["get", "degraded"], 1]));
    map.addLayer(acSymbolLayer("ac-deg", "d", ["==", ["get", "degraded"], 1]));
    addVesselIcons();
    map.addLayer({
      id: "vs-vec", type: "line", source: "vessel-vec", minzoom: 7.5,
      layout: { "line-cap": "round" },
      paint: {
        "line-color": ["match", ["get", "vclass"], ...Object.entries(VS_COLORS).flat(), VS_COLORS.unknown],
        "line-width": ["interpolate", ["linear"], ["zoom"], 7.5, 0.8, 11, 1.4],
        "line-opacity": ["interpolate", ["linear"], ["zoom"], 7.5, 0, 8.5, 0.75],
      },
    });
    map.addLayer({
      id: "vs-dot",
      type: "symbol",
      source: "vessels",
      layout: {
        "icon-image": ["step", ["zoom"], vsImage("s"), VS_ZOOM_STEPS[0], vsImage("m"), VS_ZOOM_STEPS[1], vsImage("l"), VS_ZOOM_STEPS[2], vsImage("x")],
        "icon-size": 1,
        "icon-rotate": ["case", ["==", ["get", "moving"], true], ["coalesce", ["get", "rot"], 0], 0],
        "icon-rotation-alignment": "map",
        "icon-allow-overlap": true,
        "icon-ignore-placement": true,
        "symbol-sort-key": ["case", ["==", ["get", "moving"], true], 1, 0],
      },
      paint: { "icon-opacity": FADE_OPACITY },
    });
    map.addLayer({
      id: "ac-lbl", type: "symbol", source: "aircraft", minzoom: 5,
      layout: {
        visibility: "none",
        "text-field": ["coalesce", ["get", "flight"], ["get", "reg"], ["upcase", ["get", "icao"]]],
        "text-font": ["Noto Sans Regular"], "text-size": 10.5, "text-offset": [0, 1.25], "text-anchor": "top",
        "text-letter-spacing": 0.04, "text-optional": true,
      },
      paint: { "text-opacity": FADE_OPACITY, "text-color": "#bfe8cf", "text-halo-color": "#070908", "text-halo-width": 1.3 },
    });
    map.addLayer({
      id: "vs-lbl", type: "symbol", source: "vessels", minzoom: 6.5,
      filter: ["has", "name"],
      layout: {
        visibility: "none",
        "text-field": ["get", "name"],
        "text-font": ["Noto Sans Regular"], "text-size": 10, "text-offset": [0, 1.15], "text-anchor": "top", "text-optional": true,
      },
      paint: { "text-opacity": FADE_OPACITY, "text-color": ["match", ["get", "vclass"], ...Object.entries(VS_COLORS).flat(), VS_COLORS.unknown], "text-halo-color": "#070908", "text-halo-width": 1.3 },
    });
    /* SPÅR: last 2/5/10 min per aircraft, one segment per fix, coloured by that fix's NIC, fading with age */
    map.addLayer({
      id: "tracks-line", type: "line", source: "tracks",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": ["match", ["get", "band"], "red", "#ff5a3d", "yellow", "#f5c623", "green", "#3dff9a", "#7d8f86"],
        "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.8, 9, 1.6],
        "line-opacity": ["interpolate", ["linear"], ["get", "age"], 0, 0.9, 1, 0.08],
      },
    });
    map.addLayer({
      id: "sensor-pt", type: "symbol", source: "sensors",
      layout: { "icon-image": "sensor", "icon-size": 1, "icon-allow-overlap": true, "icon-ignore-placement": true },
    });
    map.addLayer({
      id: "sensor-lbl", type: "symbol", source: "sensors",
      layout: { "text-field": ["get", "label"], "text-font": ["Noto Sans Regular"], "text-size": 11, "text-offset": [0, 1.5], "text-anchor": "top", "text-allow-overlap": true, "text-letter-spacing": 0.08 },
      paint: { "text-color": SENSOR_COLOR, "text-halo-color": "#070908", "text-halo-width": 1.4 },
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
  // DELAD: follow C2 while it animates (zoom presets, H, pan keys), not only at the end.
  let syncRaf = 0;
  map.on("move", () => {
    if (state.view !== "split" || syncRaf || !window.STVAlt || window.STVAlt.isSyncing()) return;
    syncRaf = requestAnimationFrame(() => { syncRaf = 0; if (!window.STVAlt.isSyncing()) window.STVAlt.syncFromC2(); });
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
    const pb = state.playback;
    const t = (pb && pb.active && pb.clock) ? new Date(pb.clock) : now;
    const box = document.getElementById("clock-box");
    if (box) box.classList.toggle("playback", !!(pb && pb.active));
    const tag = document.getElementById("clock-pb-tag");
    if (tag) tag.classList.toggle("hidden", !(pb && pb.active));
    setText("clock-utc", utcFmt.format(t));
    setText("clock-loc", locFmt.format(t));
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

  /* v0.5.0: the jammer estimate runs by itself in the background (every 5 min); RÄKNA OM
     (Shift+K) forces a run now. Status text comes from /api/jammers. */
  function jamStatus(j) {
    if (!j) return;
    const n = (j.estimates || []).length;
    const head = {
      ok: "STÖRKÄLLOR " + n,
      too_few: "STÖRKÄLLOR FÅ STÖRDA n=" + (j.n_jammed_aircraft ?? 0),
      no_cluster: "STÖRKÄLLOR 0",
      pending: "STÖRKÄLLOR BERÄKNAS",
      error: "STÖRKÄLLOR FEL",
    }[j.state] || "STÖRKÄLLOR --";
    setText("st-heat", head + " · " + (j.text || ""));
  }
  async function loadHeatmap(recompute) {
    try {
      if (recompute) {
        setText("st-heat", "STÖRKÄLLOR RÄKNAR… · tvingad beräkning");
        const r = await fetch("/api/localize", { method: "POST" });
        if (r.ok) jamStatus(await r.json());
        if (window.STV40 && window.STV40.paintJammer) window.STV40.paintJammer();
      }
      const at = state.playback?.active && state.playback.frameTs ? "?at=" + encodeURIComponent(state.playback.frameTs) : "";
      const fc = await (await fetch("/api/heatmap" + at)).json();
      state.heat = fc;
      const sig = fc.meta ? fc.meta.ts + "|" + fc.meta.n_cells : "none";
      if (sig !== state.heatSig && map.getSource("heat")) {
        state.heatSig = sig;
        map.getSource("heat").setData({ type: "FeatureCollection", features: fc.features || [] });
      }
      if (at) {
        const m = fc.meta;
        setText("st-heat", m ? `SANNOLIKHET 50% ${Math.round(m.area_50_km2 || 0)} KM² · 90% ${Math.round(m.area_90_km2 || 0)} KM²` : "SANNOLIKHET --");
      } else if (!recompute) {
        jamStatus(await (await fetch("/api/jammers")).json());
      }
    } catch (err) {
      setText("st-heat", "STÖRKÄLLOR FEL");
    }
  }

  /* zoom-adaptive H3 resolution: stored res 5 over the region, finer cells when zoomed in */
  function hexRes() {
    const z = map.getZoom();
    // v0.5.0 live layer: rolling 60 min, coarse cells over the region so jamming lights up
    return z >= 8.5 ? 6 : z >= 6.5 ? 5 : 4;
  }
  let hexResLoaded = 0;
  map.on("zoomend", async () => {
    const r = hexRes();
    if (r === hexResLoaded || state.playback.active) return;
    hexResLoaded = r;
    try {
      const hex = await (await fetch("/api/hexes" + "?res=" + r + "&live=1")).json();
      if (map.getSource("hexes") && hexRes() === r) map.getSource("hexes").setData(hex);
    } catch (_) { /* next refresh retries */ }
  });

  async function loadTracks() {
    if (!state.layers.tracks || state.playback.active || !map.getSource("tracks")) return;
    try {
      const fc = await (await fetch("/api/tracks")).json();
      if (map.getSource("tracks")) map.getSource("tracks").setData(fc);
      state.trackCount = (fc.features || []).length;
    } catch (_) { /* next refresh */ }
  }

  async function refresh() {
    if (state.playback.active) return;
    try {
      const [st, hex, ac, vs, al, sp, sn] = await Promise.all([
        fetch("/api/status").then((r) => r.json()),
        fetch("/api/hexes" + "?res=" + hexRes() + "&live=1").then((r) => r.json()),
        fetch("/api/aircraft").then((r) => r.json()),
        fetch("/api/vessels").then((r) => r.json()),
        fetch("/api/alerts").then((r) => r.json()),
        fetch("/api/spoofing").then((r) => r.json()),
        fetch("/api/sensors").then((r) => r.json()).catch(() => ({ sensors: [] })),
      ]);
      state.spoof = sp;
      setSensors(sn.sensors || []);
      if (map.getSource("spoof")) map.getSource("spoof").setData({ type: "FeatureCollection", features: sp.features || [] });
      state.lastStatus = st;
      state.alerts = al.alerts || [];
      state.aircraft = (ac.features || []).map((f) => ({ ...f.properties, _lng: f.geometry.coordinates[0], _lat: f.geometry.coordinates[1] }));
      state.vessels = (vs.features || []).map((f) => ({ ...f.properties, _lng: f.geometry.coordinates[0], _lat: f.geometry.coordinates[1] }));
      if (map.getSource("hexes")) { map.getSource("hexes").setData(hex); hexResLoaded = hex.res && hex.res > 5 ? hex.res : 0; }
      if (map.getSource("aircraft")) map.getSource("aircraft").setData(ac);
      loadTracks();
      setVessels(vs);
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
    const fh = st.feed_health;
    if (fh) {
      setText("st-health", fh.text || "FLÖDEN --");
      setClass("st-health", fh.n_active && fh.n_ok === fh.n_active ? "ok" : fh.n_ok ? "warn" : "bad");
    }
    setText("st-upd", "UPD " + (feed.last_update ? feed.last_update.slice(11, 19) : "--:--:--"));
    setText("st-ac", "AC " + (st.counts?.aircraft || 0));
    setText("st-vs", "VS " + (st.counts?.vessels || 0));
    paintAisSources(st.ais || {});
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
    if (typeof paintRx === "function") paintRx(st.receivers);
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
  const LAGE_COLORS = ["#3dffc8", "#f5a623", "#ff4d6d", "#6aa9ff", "#c084fc", "#9aa59f", "#7ee081", "#ffd166", "#ef8fb4", "#4dd0e1", "#b39ddb", "#ffab76", "#a5d6a7", "#90a4ae", "#e6ee9c"];
  state.lageSeries = state.lageSeries || "g1";
  state.lageWeek = state.lageWeek !== false;
  state.lageHours = state.lageHours || 24;
  function renderLagePicks() {
    const box = document.getElementById("trend-series");
    if (!box) return;
    const picks = [["g1", "G1 NIC-ANDEL"], ["g2", "G2 STÖRNINGSOMRÅDEN"], ["g3", "G3 MILITÄRT FLYG"]];
    let html = picks.map(([id, lbl]) => '<button type="button" class="lage-pick' + (state.lageSeries === id ? " active" : "") + '" data-lage="' + id + '" aria-pressed="' + (state.lageSeries === id) + '">' + lbl + "</button>").join("");
    html += '<button type="button" class="lage-pick' + (state.lageWeek ? " active" : "") + '" data-lage="g5" aria-pressed="' + state.lageWeek + '">G5 FÖRRA VECKAN</button>';
    [6, 24, 72].forEach((h) => { html += '<button type="button" class="lage-pick lage-h' + (state.lageHours === h ? " active" : "") + '" data-lage-h="' + h + '" aria-pressed="' + (state.lageHours === h) + '">' + h + " H</button>"; });
    box.innerHTML = html;
    box.querySelectorAll("[data-lage]").forEach((btn) => btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-lage");
      if (id === "g5") state.lageWeek = !state.lageWeek; else state.lageSeries = id;
      renderLagePicks(); drawTrends();
    }));
    box.querySelectorAll("[data-lage-h]").forEach((btn) => btn.addEventListener("click", () => {
      state.lageHours = Number(btn.getAttribute("data-lage-h")); renderLagePicks(); loadTrends();
    }));
  }
  async function loadTrends() {
    renderLagePicks();
    try {
      const data = await (await fetch("/api/lage-stats?hours=" + state.lageHours)).json();
      state.trendData = data;
      drawTrends();
    } catch (err) {
      setText("trend-legend", "Kunde inte hämta lägesstatistik: " + err);
    }
  }
  function lageLines(data) {
    const id = state.lageSeries;
    const lines = [];
    if (id === "g1") {
      const rows = data.g1_nic_share || [];
      (data.regions || []).forEach((reg, i) => {
        const pts = rows.map((r) => { const c = (r.regions || {})[reg] || {}; return (c.share == null || !c.n) ? null : 100 * c.share; });
        if (pts.some((v) => v != null)) lines.push({ label: reg, color: LAGE_COLORS[i % LAGE_COLORS.length], pts });
        if (state.lageWeek && data.has_week_ago) {
          const w = rows.map((r) => { const v = (r.week_ago || {})[reg]; return v == null ? null : 100 * v; });
          if (w.some((v) => v != null)) lines.push({ label: reg + " (förra veckan)", color: LAGE_COLORS[i % LAGE_COLORS.length], pts: w, dashed: true });
        }
      });
      return { lines, unit: "% NIC < 7", minMax: 10 };
    }
    if (id === "g2") {
      const rows = data.g2_disturbance_areas || [];
      lines.push({ label: "Yta röd+gul (km²)", color: "#f5a623", pts: rows.map((r) => Number(r.area_km2) || 0) });
      if (state.lageWeek && data.has_week_ago) lines.push({ label: "Förra veckan", color: "#f5a623", dashed: true, pts: rows.map((r) => r.week_ago_area_km2 == null ? null : Number(r.week_ago_area_km2)) });
      return { lines, unit: "km²", minMax: 100, extra: rows.length ? ("Aktiva områden nu: " + (rows[rows.length - 1].n_areas || 0)) : "" };
    }
    const rows = data.g3_military || [];
    const labels = data.military_labels || {};
    Object.keys(labels).forEach((cat, i) => {
      const pts = rows.map((r) => (r.categories || {})[cat] || 0);
      lines.push({ label: labels[cat], color: LAGE_COLORS[i % LAGE_COLORS.length], pts });
      if (state.lageWeek && data.has_week_ago) lines.push({ label: labels[cat] + " (förra veckan)", color: LAGE_COLORS[i % LAGE_COLORS.length], dashed: true, pts: rows.map((r) => (r.week_ago || {})[cat] || 0) });
    });
    return { lines, unit: "antal luftfartyg", minMax: 4 };
  }
  function drawTrends() {
    const data = state.trendData;
    const canvas = document.getElementById("trend-chart");
    if (!data || !canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    const ts = (data.g1_nic_share || []).map((r) => r.ts);
    const spec = lageLines(data);
    const label = { g1: "G1 Andel NIC < 7 per område", g2: "G2 Störningsområden och yta", g3: "G3 Militärt flyg per kategori" }[state.lageSeries];
    setText("trend-meta", label + " · " + data.hours + " h · " + data.bucket_minutes + " min-buckor · tid i UTC · T stänger");
    const L = 44, R = 10, T = 10, B = 26;
    const allV = [];
    spec.lines.forEach((ln) => ln.pts.forEach((v) => { if (v != null) allV.push(v); }));
    const maxY = Math.max(spec.minMax, ...allV) * 1.1;
    ctx.font = "10px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#7f8f86";
    ctx.strokeStyle = "#22302a";
    ctx.lineWidth = 1;
    for (let k = 0; k <= 4; k++) {
      const v = (maxY * k) / 4;
      const y = h - B - (v / maxY) * (h - T - B);
      ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(w - R, y); ctx.stroke();
      ctx.fillText(v >= 100 ? v.toFixed(0) : v.toFixed(1), 2, y + 3);
    }
    const n = ts.length;
    const xAt = (i) => L + (n > 1 ? (i / (n - 1)) : 0) * (w - L - R);
    // time axis: tick each full hour, label every few hours
    const step = data.hours <= 6 ? 1 : (data.hours <= 24 ? 3 : 12);
    ts.forEach((t, i) => {
      if (!t || t.slice(14, 16) !== "00") return;
      const hr = Number(t.slice(11, 13));
      const x = xAt(i);
      ctx.strokeStyle = "#1a2520";
      ctx.beginPath(); ctx.moveTo(x, T); ctx.lineTo(x, h - B); ctx.stroke();
      if (hr % step === 0) {
        ctx.fillStyle = "#7f8f86";
        ctx.fillText((hr === 0 ? t.slice(5, 10) + " " : "") + t.slice(11, 16), x - 14, h - 8);
      }
    });
    ctx.strokeStyle = "#3a4a40";
    ctx.beginPath(); ctx.moveTo(L, h - B); ctx.lineTo(w - R, h - B); ctx.stroke();
    let any = false;
    spec.lines.forEach((ln) => {
      ctx.strokeStyle = ln.color;
      ctx.globalAlpha = ln.dashed ? 0.55 : 1;
      ctx.setLineDash(ln.dashed ? [4, 4] : []);
      ctx.lineWidth = ln.dashed ? 1 : 1.6;
      ctx.beginPath();
      let pen = false;
      ln.pts.forEach((v, i) => {
        if (v == null) { pen = false; return; }
        const x = xAt(i), y = h - B - (v / maxY) * (h - T - B);
        if (!pen) { ctx.moveTo(x, y); pen = true; } else ctx.lineTo(x, y);
        any = true;
      });
      ctx.stroke();
    });
    ctx.setLineDash([]);
    ctx.globalAlpha = 1;
    const leg = document.getElementById("trend-legend");
    if (leg) {
      const items = spec.lines.filter((l) => !l.dashed).map((l) => '<span class="lage-key"><i style="background:' + l.color + '"></i>' + escapeHtml(l.label) + "</span>").join(" ");
      let note = any ? "" : "Ingen data i fönstret ännu — serien fylls när insamlingen har kört en stund.";
      if (state.lageWeek && !data.has_week_ago) note += (note ? " " : "") + (data.week_note || "");
      else if (state.lageWeek) note += (note ? " " : "") + "Streckat = samma tid förra veckan (G5).";
      leg.innerHTML = '<div class="lage-keys">' + items + "</div>" + (spec.extra ? "<div>" + escapeHtml(spec.extra) + "</div>" : "") + '<div class="note">' + escapeHtml(spec.unit + ". " + note) + "</div>";
    }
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
  const HOVER_LAYERS = ["sensor-pt", "ac-deg", "ac-dot", "vs-dot"];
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
    if (best.layer.id === "sensor-pt") return { kind: "sn", key: String(best.properties.id) };
    const isVs = best.layer.id === "vs-dot";
    return { kind: isVs ? "vs" : "ac", key: String(isVs ? best.properties.mmsi : best.properties.icao) };
  }
  function hoverRecord(h) {
    if (!h) return null;
    if (h.kind === "ac") return state.aircraft.find((a) => String(a.icao) === h.key) || null;
    if (h.kind === "sn") { const x = (state.sensors || []).find((y) => String(y.id) === h.key); return x ? { ...x, _lng: x.lon, _lat: x.lat } : null; }
    return state.vessels.find((v) => String(v.mmsi) === h.key) || null;
  }
  const fmtNum = (v, d = 0) => (v == null || v === "" || Number.isNaN(Number(v)) ? null : Number(v).toFixed(d));
  function row(k, v) {
    return v == null || v === "" ? "" : `<span>${k}</span><span>${escapeHtml(String(v))}</span>`;
  }
  function sensorTitle(r) { return (r.family === "ais" ? "AIS-" : "ADS-B-") + TERMS.sensor; }
  // "egen:beast@s1+egen:sbs@s2+adsb.fi" -> "SENSOR Taket (BEAST) + SENSOR Masten (SBS) + adsb.fi"
  function fmtSource(src) {
    if (!src) return null;
    const all = state.sensorList || state.sensors || [];
    return String(src).split("+").map((p) => {
      const m = /^egen:([a-z-]+)@(.+)$/.exec(p);
      if (!m) return p;
      const x = all.find((y) => String(y.id) === m[2]);
      return `${TERMS.sensor} ${x ? x.name : m[2]} (${m[1].toUpperCase()})`;
    }).join(" + ");
  }
  function hoverHtml(h, r) {
    if (h.kind === "sn") {
      const st = r.receiving ? `TAR EMOT · ${r.targets} MÅL` : r.connected ? "ANSLUTEN, VÄNTAR PÅ DATA" : r.error ? "FEL: " + r.error : "ANSLUTER …";
      const plats = r.follows_home ? `samma som ${TERMS.placeLc}` : (r.place_name || "egen");
      return `<div class="hc-head"><span class="hc-tag sn">${TERMS.sensor} ${escapeHtml(String(r.index || ""))}</span><span class="hc-title">${escapeHtml(r.name || sensorTitle(r))}</span></div>
        <div class="hc-type">${escapeHtml(r.kind_label)}</div>
        <div class="kv">${row("STATUS", st)}${row(TERMS.sensorPlace, plats)}${row("POSITION", `${fmtDeg(r.lat)} N ${fmtDeg(r.lon)} E`)}${row("ANTENNHÖJD", r.alt_m == null ? null : r.alt_m + " m")}${row("KÄLLA", r.target)}${row("MEDDELANDEN", r.messages)}${row("FELAKTIGA", r.bad ? r.bad : null)}${row("MÅL", r.receiving ? r.targets : null)}</div>`;
    }
    if (h.kind === "ac") {
      const title = r.flight || r.reg || (r.icao || "").toUpperCase();
      const alt = r.alt_baro == null ? null : Number(r.alt_baro) <= 0 ? "MARK" : `${Math.round(r.alt_baro)} ft`;
      const integ = r.nic == null && r.nac_p == null ? null : `${r.nic ?? "—"} / ${r.nac_p ?? "—"}`;
      return `<div class="hc-head"><span class="hc-tag ${r.owner && r.owner !== "civ" ? "own-" + r.owner : ""}">${r.owner === "mil" ? "MIL" : r.owner === "gov" ? "STAT" : "FLYG"}</span><span class="hc-title">${escapeHtml(title)}</span>${r.degraded ? '<span class="hc-warn">GNSS-STÖRD</span>' : ""}</div>
        <div class="hc-type">${escapeHtml(r.type_label || "Okänd typ")}</div>
        <div class="kv">${row("KATEGORI", r.owner_label)}${row("REG", r.reg)}${row("ANROP", r.flight)}${row("OPERATÖR", r.operator)}${row("ICAO", (r.icao || "").toUpperCase())}${row("HÖJD", alt)}${row("FART", fmtNum(r.gs) && fmtNum(r.gs) + " kt")}${row("KURS", fmtNum(r.track) && fmtNum(r.track).padStart(3, "0") + "°")}${row("SQUAWK", r.squawk)}${row("NIC/NACP", integ)}${row("KÄLLA", fmtSource(r.source))}</div>`;
    }
    const title = r.name || r.mmsi;
    return `<div class="hc-head"><span class="hc-tag vs">FARTYG</span><span class="hc-title">${escapeHtml(String(title))}</span></div>
      <div class="hc-type">${escapeHtml(r.ship_type_label || "Okänd fartygstyp")}</div>
      <div class="kv">${row("MMSI", r.mmsi)}${row("FLAGGA", r.flag)}${row("ANROP", r.callsign)}${row("IMO", r.imo)}${row("FART", fmtNum(r.sog, 1) && fmtNum(r.sog, 1) + " kn")}${row("KURS", fmtNum(r.cog) && fmtNum(r.cog).padStart(3, "0") + "°")}${row("DESTINATION", r.destination)}${row("KÄLLA", fmtSource(r.source))}</div>`;
  }
  /* ---- Anchored boxes (hover card, pinned målrutor, airport/ATC boxes) ----
     Each box follows its map anchor in the SAME frame the map renders: positions are written
     on MapLibre "move"/"render" (and on a requestAnimationFrame for content/size changes),
     with translate3d on whole device pixels. Box sizes come from a ResizeObserver cache and the
     pane size from the map's resize event, so a frame does no layout reads at all. */
  const anchors = new Map(); // el -> {get: () => [lng, lat] | null, w, h, pos}
  const paneSize = { w: 0, h: 0 };
  function readPane() { const c = map.getContainer(); paneSize.w = c.clientWidth; paneSize.h = c.clientHeight; }
  readPane();
  map.on("resize", () => { readPane(); placeAnchors(); });
  const anchorRO = typeof ResizeObserver === "function" ? new ResizeObserver((entries) => {
    entries.forEach((en) => {
      const a = anchors.get(en.target);
      if (!a) return;
      const b = en.borderBoxSize && en.borderBoxSize[0];
      a.w = b ? b.inlineSize : en.target.offsetWidth;
      a.h = b ? b.blockSize : en.target.offsetHeight;
      placeAnchor(en.target, a);  // same frame as the size change (RO runs after layout, before paint)
    });
  }) : null;
  function anchorPos(a, p) {
    const W = paneSize.w, H = paneSize.h, w = a.w || 260, h = a.h || 160;
    let x = p.x + 16, y = p.y + 16;
    if (x + w > W - 6) x = p.x - w - 16;
    if (y + h > H - 6) y = p.y - h - 16;
    // keep the whole box on screen; clamping is continuous so it stays smooth at the edges
    x = Math.min(Math.max(4, x), Math.max(4, W - w - 4));
    y = Math.min(Math.max(4, y), Math.max(4, H - h - 4));
    return [snapPx(x), snapPx(y)];
  }
  function placeAnchor(el, a) {
    if (el.classList.contains("hidden")) return;
    const ll = a.get();
    if (!ll || ll[0] == null || ll[1] == null) return;
    const xy = anchorPos(a, map.project(ll));
    const t = "translate3d(" + xy[0] + "px," + xy[1] + "px,0)";
    if (t !== a.pos) { el.style.transform = t; a.pos = t; el.dataset.ax = xy[0]; el.dataset.ay = xy[1]; }
  }
  function placeAnchors() { anchors.forEach((a, el) => placeAnchor(el, a)); }
  let anchorRaf = 0;
  function scheduleAnchors() {
    if (anchorRaf) return;
    anchorRaf = requestAnimationFrame(() => { anchorRaf = 0; placeAnchors(); });
  }
  function anchorBox(el, get) {
    if (!el) return;
    let a = anchors.get(el);
    if (!a) {
      a = { get, w: el.offsetWidth, h: el.offsetHeight, pos: "" };
      anchors.set(el, a);
      if (anchorRO) anchorRO.observe(el);
    } else a.get = get;
    el.style.willChange = "transform";
    placeAnchor(el, a);
  }
  function unanchorBox(el) {
    if (!el || !anchors.has(el)) return;
    anchors.delete(el);
    if (anchorRO) anchorRO.unobserve(el);
  }
  // same frame as the map: pan, zoom, rotate, pitch and fly animations all emit "move"
  map.on("move", placeAnchors);
  map.on("render", () => { if (map.isMoving()) placeAnchors(); });

  const hoverEl = document.getElementById("hover-card");
  let hoverLastHtml = "";
  function paintHover() {
    if (!hoverEl) return;
    if (state.hoverDirty && !(state.hover && state.hover.pinned)) {
      state.hover = state.hoverPoint ? pickFeature(state.hoverPoint, 6) : null;
      state.hoverDirty = false;
    }
    const h = state.hover;
    const r = hoverRecord(h);
    if (!h || !r || state.view === "alt") {
      if (hoverLastHtml) { hoverEl.classList.add("hidden"); hoverLastHtml = ""; unanchorBox(hoverEl); }
      return;
    }
    const html = hoverHtml(h, r) + (h.pinned ? '<div class="hc-foot">Esc eller tryck på kartan stänger</div>' : "");
    if (html !== hoverLastHtml) {
      hoverEl.innerHTML = html;
      hoverEl.classList.remove("hidden");
      hoverEl.classList.toggle("pinned", !!h.pinned);
      hoverLastHtml = html;
    }
    // the anchor reads the live record, so data ticks move the box only as far as the target moved
    anchorBox(hoverEl, () => { const q = hoverRecord(state.hover); return q ? [q._lng, q._lat] : null; });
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
    setText("st-ring", state.ringMode === "map" ? "RING KARTA" : "RING " + TERMS.place);
    setText("home-label-k", state.ringMode === "map" ? "MITT" : TERMS.place);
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

  /* ---- ANGE PEJLPLATS: change home (pejlplats) in the app (saved to config.yaml, applied at once) ---- */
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
    setText("home-label", state.ringMode === "map" ? "KARTA" : (home().name || TERMS.place).toUpperCase());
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

  /* ---- INSTÄLLNINGAR: AIS keys + optional own receivers (applied without restart) ---- */
  const setDlg = document.getElementById("set-dlg");
  state.setDlg = false;
  const ORIGIN_TXT = { app: "SPARAD I APPEN", env: "FRÅN MILJÖVARIABEL", config: "FRÅN CONFIG.YAML", "": "SAKNAS" };
  const RX_PORT = { beast: 30005, sbs: 30003, "nmea-udp": 10110, "nmea-tcp": 10110, gnss: 2947 };
  const KIND_LABEL = { av: "AV", beast: "ADS-B BEAST", sbs: "ADS-B SBS", json: "ADS-B JSON", "nmea-tcp": "AIS NMEA TCP", "nmea-udp": "AIS NMEA UDP", "ais-http": "AIS JSON/HTTP", "ais-ws": "AIS WebSocket", gnss: "GNSS u-blox" };
  function setSection(sel) { return setDlg ? setDlg.querySelector(sel) : null; }
  function paintSettings(info) {
    if (!setDlg || !info) return;
    state.settingsInfo = info;
    setText("set-keys-file", info.keys_file || "keys.json");
    setText("set-path", TERMS.sensors + " sparas i " + (info.config_path || "config.yaml") + " · nycklar i " + (info.keys_file || "keys.json"));
    const by = { aisstream: ["aisstream_key"], barentswatch: ["barentswatch_client_id", "barentswatch_client_secret"], aishub: ["aishub_username"] };
    for (const [src, fields] of Object.entries(by)) {
      const ks = fields.map((f) => (info.keys || {})[f] || {});
      const set = ks.every((k) => k.set);
      const origin = set ? (ks[0].origin || "") : "";
      const el = setSection(`[data-state="${src}"]`);
      if (el) { el.textContent = set ? ORIGIN_TXT[origin] || "SATT" : "SAKNAS"; el.className = "set-state " + (set ? "ok" : ""); }
      const rm = setSection(`[data-src="${src}"] [data-kact="remove"]`);
      if (rm) rm.disabled = !(set && origin === "app");
    }
    paintSensorRows(info);
    paintRx(info.sensor_summary ? { ...info.sensor_summary, sensors: info.sensors } : null);
  }
  /* SENSORER: one row per sensor, any number. Rows not yet saved have no data-sid. */
  const snList = document.getElementById("sn-list");
  const snTpl = document.getElementById("sn-row-tpl");
  function snRows() { return snList ? [...snList.querySelectorAll(".sn-row")] : []; }
  function addSensorRow(cfg, opts = {}) {
    if (!snList || !snTpl) return null;
    const sec = snTpl.content.firstElementChild.cloneNode(true);
    const pos = sec.querySelector('[data-rx="position"]');
    pos.options[0].textContent = `SAMMA SOM ${TERMS.place} (följer ${TERMS.placeDef})`;
    pos.options[1].textContent = `EGEN ${TERMS.sensorPlace}`;
    sec.querySelector(".sn-confirm-q").textContent = `Ta bort ${TERMS.sensorLc}n?`;
    const c = cfg || {};
    const h = (state.settingsInfo && state.settingsInfo.home) || home();
    const own = c.position === "egen";
    sec.dataset.sid = c.id || "";
    const v = (k, val) => { const el = sec.querySelector(`[data-rx="${k}"]`); if (el) el.value = val; };
    v("name", c.name || "");
    v("kind", c.kind || "av");
    v("host", c.host || "127.0.0.1");
    v("port", c.port || RX_PORT[c.kind] || "");
    v("url", c.url || "");
    v("position", own ? "egen" : "hem");
    v("place_name", own ? (c.place_name || "") : "");
    v("lat", fmtDeg(own ? c.lat : h.lat));
    v("lon", fmtDeg(own ? c.lon : h.lon));
    v("alt_m", c.alt_m == null ? "" : String(c.alt_m));
    v("device", c.device || "");
    v("baud", c.baud ? String(c.baud) : "115200");
    snList.appendChild(sec);
    renumberRows();
    rxFields(sec);
    if (opts.focus) {
      sec.scrollIntoView({ block: "nearest" });
      const f = sec.querySelector(opts.focus === "kind" ? '[data-rx="kind"]' : '[data-rx="name"]');
      if (f) f.focus({ preventScroll: true });
    }
    return sec;
  }
  function renumberRows() {
    snRows().forEach((sec, i) => {
      const nm = sec.querySelector('[data-rx="name"]').value.trim();
      sec.querySelector(".sn-no").textContent = `${TERMS.sensor} ${i + 1}` + (nm ? " · " + nm.toUpperCase() : "");
      sec.setAttribute("aria-label", `${TERMS.sensor} ${i + 1}`);
    });
  }
  function paintSensorRows(info) {
    if (!snList) return;
    snList.textContent = "";
    const list = info.sensor_config || [];
    for (const c of list) addSensorRow(c);
    if (!list.length) addSensorRow(null); // always one row to start with (AV)
    paintRowStates(info.sensors || []);
  }
  function rxFields(sec) {
    const kind = sec.querySelector('[data-rx="kind"]').value;
    const own = sec.querySelector('[data-rx="position"]').value === "egen";
    sec.querySelectorAll(".rx-on").forEach((el) => el.classList.toggle("hidden", kind === "av"));
    sec.querySelectorAll(".rx-own").forEach((el) => el.classList.toggle("hidden", kind === "av" || !own));
    const pn = sec.querySelector(".rx-pos-now");
    if (pn) {
      const h = (state.settingsInfo && state.settingsInfo.home) || home();
      pn.textContent = kind === "av" ? "" : own ? `Egen ${TERMS.sensorPlaceLc} – referens för positionsavkodning och räckvidd.` : `Följer ${TERMS.placeDef}: ${(h.name || "").toUpperCase()} ${fmtDeg(h.lat)} N ${fmtDeg(h.lon)} E`;
    }
    const useUrl = kind === "json" || kind === "ais-http" || kind === "ais-ws";
    sec.querySelectorAll(".rx-net").forEach((el) => el.classList.toggle("hidden", kind === "av" || useUrl));
    sec.querySelectorAll(".rx-url").forEach((el) => el.classList.toggle("hidden", !useUrl));
    sec.querySelectorAll(".rx-gnss").forEach((el) => el.classList.toggle("hidden", kind !== "gnss"));
    const url = sec.querySelector('[data-rx="url"]');
    if (url) url.placeholder = kind === "ais-ws" ? "ws://127.0.0.1:8100/ais" : kind === "ais-http" ? "http://127.0.0.1:8100/api/ships.json" : "http://127.0.0.1:8080/data/aircraft.json";
    const port = sec.querySelector('[data-rx="port"]');
    if (port && RX_PORT[kind] && (!port.value || Object.values(RX_PORT).includes(Number(port.value)))) port.value = RX_PORT[kind];
    const kl = sec.querySelector(".sn-kindlbl");
    if (kl) kl.textContent = kind === "av" ? "" : KIND_LABEL[kind] || kind;
  }
  function rxText(s) {
    if (!s || !s.enabled) return "AV";
    if (s.kind === "gnss" && s.gnss && s.receiving) return s.gnss.fix ? "FIX · C/N0 " + (s.gnss.mean_cno == null ? "–" : s.gnss.mean_cno) : "INGEN FIX";
    if (s.receiving) return `LEVERERAR · ${s.targets} MÅL`;
    if (s.connected) return "ANSLUTEN, VÄNTAR";
    return s.error ? "FEL" : "ANSLUTER";
  }
  function rxState(s) { return !s || !s.enabled ? "" : s.receiving ? "ok" : s.connected ? "warn" : s.error ? "bad" : "warn"; }
  function paintRowStates(list) {
    const by = Object.fromEntries((list || []).map((x) => [x.id, x]));
    for (const sec of snRows()) {
      const s = by[sec.dataset.sid];
      const el = sec.querySelector("[data-rxstate]");
      const kindNow = sec.querySelector('[data-rx="kind"]').value;
      const dirty = !sec.dataset.sid || (s && s.kind !== kindNow);
      if (el) { el.textContent = dirty ? (kindNow === "av" ? "AV" : "EJ SPARAD") : rxText(s); el.className = "set-state " + (dirty ? "" : rxState(s)); }
      const gn = sec.querySelector(".rx-gnss-now");
      if (gn) {
        const g = s && s.gnss;
        gn.classList.toggle("hidden", !g || kindNow !== "gnss");
        if (g) {
          const cons = Object.entries(g.cno || {}).map(([k, v]) => k + " " + v).join(" · ");
          gn.textContent = (g.fix ? "FIX" : "INGEN FIX") + (g.num_sv != null ? " · " + g.num_sv + " sat" : "") +
            (g.mean_cno != null ? " · C/N0 " + g.mean_cno + " dB-Hz" : "") + (cons ? " (" + cons + ")" : "") +
            (g.jam_ind != null ? " · jamInd " + g.jam_ind : "") + (g.jam_state_text ? " · störläge " + g.jam_state_text : "");
          gn.className = "rx-gnss-now " + (!g.fix || g.jam_state >= 2 ? "bad" : "ok");
        }
      }
      const r = sec.querySelector(".set-res");
      if (s && s.enabled && s.error && !s.receiving && r && !r.dataset.busy) r.textContent = "Senaste fel: " + s.error;
      else if (s && s.receiving && r && !r.dataset.busy && /^Senaste fel/.test(r.textContent)) r.textContent = "";
    }
  }
  // Status bar SENSOR: summary of all sensors; hover lists each one.
  function paintRx(sum) {
    const list = (sum && sum.sensors) || [];
    const on = list.filter((x) => x.enabled);
    let txt = TERMS.sensor + " AV", cls = "";
    if (on.length) {
      const ok = on.filter((x) => x.receiving).length, bad = on.filter((x) => !x.receiving && !x.connected && x.error).length;
      const targets = on.reduce((a, x) => a + (x.receiving ? x.targets || 0 : 0), 0);
      txt = (on.length === 1 ? TERMS.sensor : TERMS.sensors) + ` ${ok}/${on.length}` + (ok ? ` · ${targets} MÅL` : "") + (bad ? ` · ${bad} FEL` : "");
      cls = bad && !ok ? "bad" : bad || ok < on.length ? "warn" : "ok";
    }
    setText("st-rx", txt);
    setClass("st-rx", cls);
    const el = document.getElementById("st-rx");
    if (el) el.title = (list.length ? list.map((x) => `${x.name} (${x.kind_label}): ${rxText(x)}${x.error && !x.receiving ? " – " + x.error : ""}${x.target ? " · " + x.target : ""}`).join("\n") : `Inga ${TERMS.sensorsLc}.`) + "\n\nKlicka för INSTÄLLNINGAR (O).";
    paintRowStates(list);
  }
  async function loadSettings() {
    try { paintSettings(await (await fetch("/api/settings")).json()); } catch (err) { setText("set-err", "Kunde inte läsa inställningar: " + err); }
  }
  // Put a sensorplats in a row (from the map menu "NY SENSOR HÄR" or KARTANS MITT); saved with SPARA.
  function prefillSensor(sec, lat, lon) {
    if (!sec) return;
    sec.querySelector('[data-rx="position"]').value = "egen";
    sec.querySelector('[data-rx="lat"]').value = fmtDeg(lat);
    sec.querySelector('[data-rx="lon"]').value = fmtDeg(lon);
    rxFields(sec);
    sec.scrollIntoView({ block: "nearest" });
    const res = sec.querySelector(".set-res");
    if (sec.querySelector('[data-rx="kind"]').value === "av") resLine(res, null, `Välj typ och tryck SPARA ${TERMS.sensors} (Enter).`);
    else resLine(res, null, `Ny ${TERMS.sensorPlaceLc} ifylld – tryck SPARA ${TERMS.sensors} (Enter).`);
  }
  // A blank AV row (the first one shown) is reused instead of adding another.
  function blankRow() {
    return snRows().find((sec) => !sec.dataset.sid && sec.querySelector('[data-rx="kind"]').value === "av" && !sec.querySelector('[data-rx="name"]').value.trim()) || null;
  }
  function newSensorRow(focus = "name") {
    const sec = addSensorRow(null, { focus });
    return sec;
  }
  // Per-source AIS state: status bar (AIS …) and the list at the top of INSTÄLLNINGAR.
  const AIS_ABBR = { digitraffic: "DT", kystverket: "KV", aisstream: "AS", barentswatch: "BW", aishub: "AH", egen: "EGEN" };
  const AIS_STATE_TXT = { ok: "LEVERERAR", warn: "ANSLUTEN", bad: "FEL", off: "AV" };
  function paintAisSources(ais) {
    const src = ais.sources || [];
    if (!src.length) return;
    const live = src.filter((x) => x.state === "ok" || x.state === "warn");
    const txt = ais.hint && /^Bara Östersjön/.test(ais.hint) ? "AIS BARA ÖSTERSJÖN" : "AIS " + ((src.some((x) => x.state === "ok") ? src.filter((x) => x.state === "ok") : live).map((x) => AIS_ABBR[x.id] || x.id).join("+") || "--");
    setText("st-ais", txt);
    setClass("st-ais", ais.hint ? "warn" : live.length ? "ok" : "bad");
    const el = document.getElementById("st-ais");
    if (el) el.title = src.map((x) => `${x.label}: ${AIS_STATE_TXT[x.state]}${x.n != null ? " · " + x.n + " fartyg" : ""}${x.detail ? " · " + x.detail : ""} (${x.area})`).join("\n") + (ais.hint ? "\n\n" + ais.hint : "") + "\n\nKlicka för INSTÄLLNINGAR (O).";
    const list = document.getElementById("ais-src-list");
    if (list) {
      const html = src.map((x) => `<div class="ais-src ${x.state}"><b>${escapeHtml(x.label)}</b><span class="st">${AIS_STATE_TXT[x.state]}${x.n != null ? " · " + x.n + " FARTYG" : ""}</span><span class="ar">${escapeHtml(x.area)}${x.detail ? " – " + escapeHtml(x.detail) : ""}</span></div>`).join("");
      if (list.innerHTML !== html) list.innerHTML = html;
    }
    setText("ais-hint", ais.hint || "");
    paintAisBanner(ais.banner || {});
  }
  // Map banner: west coast missing (no aisstream key) or aisstream failing. Dismissal lasts until the state changes.
  function paintAisBanner(b) {
    const el = document.getElementById("ais-banner");
    if (!el) return;
    const sig = b.level ? b.level + "|" + b.text : "";
    const hidden = !sig || sessionStorage.getItem("stv.aisBannerX") === sig;
    el.classList.toggle("hidden", hidden);
    el.dataset.level = b.level || "";
    el.dataset.sig = sig;
    if (!hidden) setText("ais-banner-txt", b.text);
  }
  (() => {
    const go = document.getElementById("ais-banner-go");
    const x = document.getElementById("ais-banner-x");
    if (go) go.addEventListener("click", () => openSettings());
    if (x) x.addEventListener("click", () => {
      const el = document.getElementById("ais-banner");
      sessionStorage.setItem("stv.aisBannerX", el.dataset.sig || "");
      el.classList.add("hidden");
    });
  })();
  (() => {
    const el = document.getElementById("st-rx");
    if (!el) return;
    el.addEventListener("click", () => openSensors());
    el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); openSensors(); } });
  })();
  (() => {
    const el = document.getElementById("st-ais");
    if (!el) return;
    el.addEventListener("click", () => openSettings());
    el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); openSettings(); } });
  })();
  const snDlg = document.getElementById("sn-dlg");
  state.snDlg = false;
  async function openSettings(focus, prefill) {
    if (focus === "sensors" || prefill) { await openSensors(prefill); return; }
    if (!setDlg) return;
    closeCtxMenu();
    if (state.help) setHelpOpen(false);
    setText("set-err", "");
    setDlg.querySelectorAll("input[type=password]").forEach((el) => { el.value = ""; });
    setDlg.querySelectorAll(".set-res").forEach((el) => { el.textContent = ""; el.className = "set-res"; });
    state.setDlg = true;
    setDlg.classList.remove("hidden");
    setDlg.setAttribute("aria-hidden", "false");
    await loadSettings();
    requestAnimationFrame(() => { const el = setDlg.querySelector("input"); if (el) el.focus(); });
  }
  async function openSensors(prefill) {
    if (!snDlg) { return openSettings(); }
    closeCtxMenu();
    if (state.help) setHelpOpen(false);
    if (state.setDlg) closeSettings();
    state.snDlg = true;
    snDlg.classList.remove("hidden");
    snDlg.setAttribute("aria-hidden", "false");
    await loadSettings();
    if (prefill) {
      const sec = blankRow() || newSensorRow("kind");
      prefillSensor(sec, prefill.lat, prefill.lon);
      const k = sec && sec.querySelector('[data-rx="kind"]');
      if (k) k.focus({ preventScroll: true });
    } else {
      const first = snRows()[0];
      const k = first && first.querySelector('[data-rx="name"]');
      if (k) k.focus({ preventScroll: true });
    }
  }
  function closeSensors() {
    if (!snDlg) return;
    state.snDlg = false;
    snDlg.classList.add("hidden");
    snDlg.setAttribute("aria-hidden", "true");
  }
  // Map menu "ANGE SENSORPLATS HÄR" -> a sensor in the list moves at once (saved to config.yaml);
  // "NY SENSOR HÄR" opens INSTÄLLNINGAR with a new row and the place filled in.
  async function sensorHere(id, lat, lon) {
    closeCtxMenu();
    if (!id) { openSensors({ lat, lon }); return; }
    try {
      const j = await postJson("/api/settings/sensor-position", { id, lat, lon });
      if (!j.ok) { toast(j.error || "Kunde inte spara " + TERMS.sensorPlaceLc); return; }
      state.settingsInfo = j;
      setSensors(j.sensors || []);
      paintRx(j.sensor_summary ? { ...j.sensor_summary, sensors: j.sensors } : null);
      window.dispatchEvent(new Event("stv:data"));
      const x = (j.sensors || []).find((y) => y.id === id) || {};
      toast(`${TERMS.sensorPlace} för ${x.name || TERMS.sensorLc} satt: ${fmtDeg(lat)} N ${fmtDeg(lon)} E`);
    } catch (err) { toast("Kunde inte nå servern: " + err); }
  }
  function toast(msg) {
    let el = document.getElementById("stv-toast");
    if (!el) { el = document.createElement("div"); el.id = "stv-toast"; el.className = "stv-toast"; el.setAttribute("role", "status"); document.body.appendChild(el); }
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toast.t);
    toast.t = setTimeout(() => el.classList.remove("show"), 3500);
  }
  function closeSettings() {
    if (!setDlg) return;
    state.setDlg = false;
    setDlg.classList.add("hidden");
    setDlg.setAttribute("aria-hidden", "true");
    setDlg.querySelectorAll("input[type=password]").forEach((el) => { el.value = ""; });
  }
  async function postJson(url, body) {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return r.json();
  }
  function keyValues(sec) {
    const vals = {};
    sec.querySelectorAll("input[data-field]").forEach((el) => { vals[el.dataset.field] = el.value.trim(); });
    return vals;
  }
  function resLine(el, ok, txt) { if (!el) return; el.textContent = txt; el.className = "set-res " + (ok ? "ok" : ok === false ? "bad" : ""); }
  async function keySourceAction(sec, act) {
    const src = sec.dataset.src;
    const res = sec.querySelector(".set-res");
    try {
      if (act === "test") {
        resLine(res, null, src === "aisstream" ? "TESTAR … aisstream.io kan ta upp till en minut att svara" : "TESTAR …");
        const j = await postJson("/api/settings/test-key", { source: src, values: keyValues(sec) });
        resLine(res, !!j.ok, j.detail || (j.ok ? "OK" : "Misslyckades"));
      } else if (act === "save") {
        const vals = keyValues(sec);
        if (Object.values(vals).some((v) => !v)) { resLine(res, false, "Fyll i alla fält först."); return; }
        resLine(res, null, "SPARAR …");
        const j = await postJson("/api/settings/keys", { source: src, values: vals });
        if (!j.ok) { resLine(res, false, j.error || "Kunde inte spara."); return; }
        sec.querySelectorAll("input[data-field]").forEach((el) => { el.value = ""; });
        paintSettings(j);
        resLine(res, true, "Sparad. Används från nästa hämtning – ingen omstart.");
      } else if (act === "remove") {
        resLine(res, null, "TAR BORT …");
        const j = await postJson("/api/settings/keys", { source: src, remove: true });
        if (!j.ok) { resLine(res, false, j.error || "Kunde inte ta bort."); return; }
        paintSettings(j);
        const k = ((j.keys || {})[Object.keys(keyValues(sec))[0]] || {});
        resLine(res, true, k.set ? "Borttagen ur appen. OBS: en nyckel finns kvar via " + (k.origin === "env" ? "miljövariabeln " + k.env : "config.yaml") + "." : "Borttagen.");
      }
    } catch (err) { resLine(res, false, "Kunde inte nå servern: " + err); }
  }
  function rxInput(sec) {
    const g = (k) => { const el = sec.querySelector(`[data-rx="${k}"]`); return el ? el.value.trim() : ""; };
    const own = g("position") === "egen";
    const kind = g("kind");
    return {
      id: sec.dataset.sid || "", name: g("name"), kind, host: g("host") || "127.0.0.1", port: Number(g("port")) || 0, url: (kind === "json" || kind === "ais-http" || kind === "ais-ws") ? g("url") : "",
      position: own ? "egen" : "hem", place_name: own ? g("place_name") : "",
      lat: own ? g("lat").replace(",", ".") : null, lon: own ? g("lon").replace(",", ".") : null,
      alt_m: g("alt_m").replace(",", ".") || null,
      device: kind === "gnss" ? g("device") : "", baud: kind === "gnss" ? (Number(g("baud")) || 115200) : 115200,
    };
  }
  async function testRx(sec) {
    const res = sec.querySelector(".set-res");
    res.dataset.busy = "1";
    resLine(res, null, "TESTAR ANSLUTNING (upp till 6 s) …");
    try {
      const j = await postJson("/api/settings/test-receiver", { list: true, input: rxInput(sec) });
      resLine(res, !!j.ok, j.detail || (j.ok ? "OK" : "Misslyckades"));
    } catch (err) { resLine(res, false, "Kunde inte nå servern: " + err); }
    delete res.dataset.busy;
  }
  // Rows that are AV, unnamed and never saved are just the empty starter row: not stored.
  function rowsToSave() {
    return snRows().map(rxInput).filter((x) => x.id || x.kind !== "av" || x.name);
  }
  async function saveRx(e) {
    if (e) e.preventDefault();
    setText("set-err", "SPARAR …");
    try {
      const j = await postJson("/api/settings/sensors", { sensors: rowsToSave() });
      if (!j.ok) { setText("set-err", j.error || "Kunde inte spara."); return; }
      paintSettings(j);
      setSensors(j.sensors || []);
      window.dispatchEvent(new Event("stv:data"));
      const n = (j.sensor_config || []).length;
      setText("set-err", `${n} ${n === 1 ? TERMS.sensorLc : TERMS.sensorsLc} sparade och startade – ingen omstart behövs.`);
    } catch (err) { setText("set-err", "Kunde inte nå servern: " + err); }
  }
  function askRemove(sec, ask) {
    sec.querySelector(".sn-btns").classList.toggle("hidden", ask);
    sec.querySelector(".sn-confirm").classList.toggle("hidden", !ask);
    const f = sec.querySelector(ask ? '[data-ract="remove-no"]' : '[data-ract="remove"]');
    if (f) f.focus();
  }
  async function removeRow(sec) {
    const sid = sec.dataset.sid;
    const res = sec.querySelector(".set-res");
    if (sid) {
      resLine(res, null, "TAR BORT …");
      try {
        const j = await postJson("/api/settings/sensor-remove", { id: sid });
        if (!j.ok) { resLine(res, false, j.error || "Kunde inte ta bort."); askRemove(sec, false); return; }
        state.settingsInfo = j;
        setSensors(j.sensors || []);
        window.dispatchEvent(new Event("stv:data"));
      } catch (err) { resLine(res, false, "Kunde inte nå servern: " + err); return; }
    }
    const rows = snRows();
    const i = rows.indexOf(sec);
    sec.remove();
    if (!snRows().length) addSensorRow(null);
    renumberRows();
    const next = snRows()[Math.min(i, snRows().length - 1)];
    const f = next && next.querySelector('[data-ract="remove"]');
    if (f) f.focus();
    setText("set-err", `${TERMS.sensor} borttagen.`);
  }
  if (setDlg) {
    document.getElementById("set-close").addEventListener("click", closeSettings);
    document.getElementById("set-cancel").addEventListener("click", closeSettings);
    const sb = document.getElementById("settings-btn");
    if (sb) sb.addEventListener("click", () => openSettings());
    setDlg.querySelectorAll("[data-kact]").forEach((b) => b.addEventListener("click", () => keySourceAction(b.closest(".set-src"), b.dataset.kact)));
    setDlg.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeSettings(); }
    });
    setDlg.addEventListener("mousedown", (e) => { if (e.target === setDlg) closeSettings(); });
    const wr = document.getElementById("wiz-reopen");
    if (wr) wr.addEventListener("click", () => { closeSettings(); if (window.STV40) window.STV40.openWizard(true); });
  }
  if (snDlg) {
    const snForm = document.getElementById("sn-form");
    if (snForm) snForm.addEventListener("submit", saveRx);
    const snClose = document.getElementById("sn-close");
    const snCancel = document.getElementById("sn-cancel");
    if (snClose) snClose.addEventListener("click", closeSensors);
    if (snCancel) snCancel.addEventListener("click", closeSensors);
    const nbtn = document.getElementById("sensors-btn");
    if (nbtn) nbtn.addEventListener("click", () => openSensors());
    snDlg.addEventListener("click", (e) => {
      const b = e.target.closest("[data-ract]");
      if (!b) return;
      const sec = b.closest(".sn-row");
      if (!sec) return;
      const act = b.dataset.ract;
      if (act === "test") testRx(sec);
      else if (act === "center") {
        const c = state.view === "alt" && window.STVAlt && window.STVAlt.getMap() ? window.STVAlt.getMap().getCenter() : map.getCenter();
        prefillSensor(sec, c.lat, c.lng);
      } else if (act === "remove") askRemove(sec, true);
      else if (act === "remove-no") askRemove(sec, false);
      else if (act === "remove-yes") removeRow(sec);
    });
    snDlg.addEventListener("change", (e) => {
      const el = e.target;
      if (el.matches && el.matches('[data-rx="kind"], [data-rx="position"]')) { rxFields(el.closest(".sn-row")); paintRowStates((state.settingsInfo || {}).sensors || []); }
    });
    snDlg.addEventListener("input", (e) => { if (e.target.matches && e.target.matches('[data-rx="name"]')) renumberRows(); });
    const addBtn = document.getElementById("sn-add");
    if (addBtn) addBtn.addEventListener("click", () => newSensorRow("name"));
    snDlg.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        e.preventDefault(); e.stopPropagation();
        const conf = e.target.closest && e.target.closest(".sn-confirm:not(.hidden)");
        if (conf) { askRemove(conf.closest(".sn-row"), false); return; }
        closeSensors();
        return;
      }
      if (e.altKey && (e.key === "n" || e.key === "N")) { e.preventDefault(); newSensorRow("name"); return; }
      if (e.key === "Enter" && e.target && e.target.tagName === "BUTTON") e.stopPropagation();
    });
    snDlg.addEventListener("mousedown", (e) => { if (e.target === snDlg) closeSensors(); });
  }

  // Right-click (mouse) or long-press (touch) on a map: small menu "ANGE PEJLPLATS HÄR" + "ANGE SENSORPLATS HÄR".
  let ctxAt = null;
  const ctxSub = document.getElementById("ctx-sub");
  const ctxSensorBtn = document.getElementById("ctx-sensor-btn");
  function ctxItems() { return [...ctxMenu.querySelectorAll("button")].filter((b) => b.offsetParent !== null); }
  function setCtxSub(open, focusFirst) {
    if (!ctxSub) return;
    if (open) {
      const list = state.sensorList || state.sensors || [];
      ctxSub.innerHTML = list.map((x) => `<button type="button" role="menuitem" data-ctx-sid="${escapeHtml(x.id)}">${escapeHtml(x.name)} <em>${escapeHtml(x.kind_label)}</em></button>`).join("")
        + `<button type="button" role="menuitem" data-ctx-sid="" class="ctx-new">+ NY ${TERMS.sensor} HÄR</button>`;
    }
    ctxSub.classList.toggle("hidden", !open);
    if (ctxSensorBtn) ctxSensorBtn.setAttribute("aria-expanded", open ? "true" : "false");
    const w = ctxMenu.offsetWidth || 200, h = ctxMenu.offsetHeight || 60;
    const r = ctxMenu.getBoundingClientRect();
    if (r.bottom > window.innerHeight - 4 || r.right > window.innerWidth - 4) {
      ctxMenu.style.transform = `translate(${snapPx(Math.max(4, Math.min(r.left, window.innerWidth - w - 6)))}px, ${snapPx(Math.max(4, Math.min(r.top, window.innerHeight - h - 6)))}px)`;
    }
    if (open && focusFirst) { const b = ctxSub.querySelector("button"); if (b) b.focus(); }
  }
  function openCtxMenu(clientX, clientY, lat, lon) {
    if (!ctxMenu) return;
    ctxAt = { lat, lon };
    setText("ctx-coord", `${fmtDeg(lat)} N  ${fmtDeg(lon)} E`);
    setCtxSub(false);
    ctxMenu.classList.remove("hidden");
    const w = ctxMenu.offsetWidth || 200, h = ctxMenu.offsetHeight || 60;
    const x = Math.min(clientX, window.innerWidth - w - 6), y = Math.min(clientY, window.innerHeight - h - 6);
    ctxMenu.style.transform = `translate(${snapPx(Math.max(4, x))}px, ${snapPx(Math.max(4, y))}px)`;
    const btn = ctxMenu.querySelector("button");
    if (btn) btn.focus();
  }
  // Keyboard: M opens the menu at the map centre (the crosshair).
  function openCtxAtCenter() {
    const m = state.view === "alt" && window.STVAlt && window.STVAlt.getMap() ? window.STVAlt.getMap() : map;
    const el = state.view === "alt" ? document.getElementById("alt-map") : map.getContainer();
    const r = el.getBoundingClientRect();
    const c = m.getCenter();
    openCtxMenu(r.left + r.width / 2, r.top + r.height / 2, c.lat, c.lng);
  }
  function closeCtxMenu() { if (ctxMenu) { ctxMenu.classList.add("hidden"); if (ctxSub) ctxSub.classList.add("hidden"); } }
  if (ctxMenu) {
    ctxMenu.querySelector('[data-ctx="home-here"]').addEventListener("click", () => { if (ctxAt) openHomeDialog({ name: "", lat: ctxAt.lat, lon: ctxAt.lon }); });
    // Click / Enter opens the list (hover opens it too); keyboard users land on the first sensor.
    if (ctxSensorBtn) ctxSensorBtn.addEventListener("click", (e) => setCtxSub(true, e.detail === 0));
    if (ctxSensorBtn) ctxSensorBtn.addEventListener("mouseenter", () => { if (ctxSub.classList.contains("hidden")) setCtxSub(true, false); });
    if (ctxSub) ctxSub.addEventListener("click", (e) => { const b = e.target.closest("[data-ctx-sid]"); if (b && ctxAt) sensorHere(b.dataset.ctxSid, ctxAt.lat, ctxAt.lon); });
    ctxMenu.addEventListener("keydown", (e) => {
      const k = e.key;
      if (k === "Escape") {
        e.stopPropagation(); e.preventDefault();
        if (ctxSub && !ctxSub.classList.contains("hidden") && ctxSub.contains(document.activeElement)) { setCtxSub(false); ctxSensorBtn.focus(); } else closeCtxMenu();
        return;
      }
      if (["ArrowDown", "ArrowUp", "ArrowRight", "ArrowLeft", "Home", "End", "Enter", " "].includes(k)) e.stopPropagation();
      const items = ctxItems();
      const i = items.indexOf(document.activeElement);
      if (k === "ArrowDown" || k === "ArrowUp") { e.preventDefault(); const n = items.length; items[(i + (k === "ArrowDown" ? 1 : -1) + n) % n].focus(); }
      else if (k === "Home" || k === "End") { e.preventDefault(); items[k === "Home" ? 0 : items.length - 1].focus(); }
      else if (k === "ArrowRight" && document.activeElement === ctxSensorBtn) { e.preventDefault(); setCtxSub(true, true); }
      else if (k === "ArrowLeft" && ctxSub && ctxSub.contains(document.activeElement)) { e.preventDefault(); setCtxSub(false); ctxSensorBtn.focus(); }
    });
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
    const drw = document.getElementById("dr-win");
    if (drw && !drw.classList.contains("hidden") && window.STV40) { window.STV40.closeDaily(); return; }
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
    "labels": () => toggleLabels(),
    "vs-type-cycle": () => cycleVesselType(),
    "vs-type-all": () => { state.vsHidden = new Set(); applyVesselFilter(); },
    "vs-type-cargo": () => toggleVesselType("cargo"),
    "vs-type-tanker": () => toggleVesselType("tanker"),
    "vs-type-passenger": () => toggleVesselType("passenger"),
    "vs-type-fishing": () => toggleVesselType("fishing"),
    "vs-type-tug": () => toggleVesselType("tug"),
    "vs-type-hsc": () => toggleVesselType("hsc"),
    "vs-type-leisure": () => toggleVesselType("leisure"),
    "vs-type-authority": () => toggleVesselType("authority"),
    "vs-type-military": () => toggleVesselType("military"),
    "vs-type-other": () => toggleVesselType("other"),
    "vs-type-unknown": () => toggleVesselType("unknown"),
    "layer-vessels": () => toggleLayer("vessels"),
    "layer-hex": () => toggleLayer("hex"),
    "radio-min-all": () => window.STV40 && window.STV40.toggleMinAll(),
    "layer-tracks": () => { toggleLayer("tracks"); if (state.layers.tracks) loadTracks(); },
    "layer-rings": () => toggleLayer("rings"),
    "layer-grid": () => toggleLayer("grid"),
    "layer-alerts": () => toggleLayer("alerts"),
    "layer-spoof": () => toggleLayer("spoof"),
    "layer-heat": () => toggleHeat(),
    "heat-recompute": () => recomputeHeat(),
    "heat-smooth": () => window.STV40 && window.STV40.setHeatSmoothPref(!window.STV40.heatSmooth()),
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
    "settings": () => (state.setDlg ? closeSettings() : openSettings()),
    "sensors": () => (state.snDlg ? closeSensors() : openSensors()),
    "debug": () => window.STV40 && window.STV40.toggleDebug(),
    "atc": () => window.STV40 && window.STV40.toggleAtc(),
    "report-archive": () => window.STV40 && window.STV40.openArchive(),
    "daily-report": () => window.STV40 && window.STV40.toggleDaily(),
    "osint": () => window.STV40 && window.STV40.toggleOsint(),
    "cases": () => window.STV40 && window.STV40.toggleCases(),
    "quality": () => window.STV40 && window.STV40.toggleQuality(),
    "close-cards": () => window.STV40 && window.STV40.toggleCards(),
    "wizard": () => window.STV40 && window.STV40.openWizard(true),
    "map-menu": () => openCtxAtCenter(),
    "owner-filter": () => cycleOwnerFilter(),
    "layer-pairwise": () => window.STV40 && window.STV40.togglePairwise(),
    "layer-jamsites": () => window.STV40 && window.STV40.toggleJamSites(),
    "jamsites-edit": () => window.STV40 && window.STV40.toggleJamSitesEdit(),
    "sound": () => window.STV40 && window.STV40.toggleSound(),
    "feed-adsb": () => window.STV40 && window.STV40.toggleFeed("adsb"),
    "feed-digitraffic": () => window.STV40 && window.STV40.toggleFeed("digitraffic"),
    "feed-kystverket": () => window.STV40 && window.STV40.toggleFeed("kystverket"),
    "feed-aisstream": () => window.STV40 && window.STV40.toggleFeed("aisstream"),
    "feed-aishub": () => window.STV40 && window.STV40.toggleFeed("aishub"),
    "feed-barentswatch": () => window.STV40 && window.STV40.toggleFeed("barentswatch"),
    "feed-egna": () => window.STV40 && window.STV40.toggleFeed("egna"),
    "feed-osint": () => window.STV40 && window.STV40.toggleFeed("osint"),
    "feed-rinex": () => window.STV40 && window.STV40.toggleFeed("rinex"),
    "feed-notam": () => window.STV40 && window.STV40.toggleFeed("notam"),
    "layer-rinex": () => window.STV40 && window.STV40.toggleRinexLayer(),
    "layer-radio": () => window.STV40 && window.STV40.toggleRadioLayer(),
    "radio-player": () => window.STV40 && window.STV40.setRadioPlayerPref(!window.STV40.radioPrefs().radio_player),
  };
  const PB_ONLY = new Set(["pb-play", "pb-back1", "pb-fwd1", "pb-back10", "pb-fwd10", "pb-first", "pb-last", "pb-speed"]);
  function runAction(id) {
    const fn = ACTIONS[id];
    if (!fn) return false;
    if (PB_ONLY.has(id) && !state.playback.active) return false;
    fn();
    // keys, buttons and scripted calls all repaint the lit/aria-pressed state at once (not on the next tick)
    try { paintControls(); paintTopbar(); } catch (_) { /* before first paint */ }
    return true;
  }

  /* Keyboard map -> action id. Shift variants are resolved in keyAction(). */
  const KEYMAP = {
    "1": "zoom-1", "2": "zoom-2", "3": "zoom-3", "4": "zoom-4", "5": "zoom-5", "6": "zoom-6", "7": "zoom-region", "c": "ring-mode",
    "+": "zoom-in", "=": "zoom-in", "-": "zoom-out", "_": "zoom-out",
    "h": "home", "å": "osint", "ä": "layer-pairwise", "ö": "sound",
    "ArrowLeft": "pan-left", "a": "pan-left", "ArrowRight": "pan-right", "d": "pan-right",
    "ArrowUp": "pan-up", "w": "pan-up", "ArrowDown": "pan-down", "s": "pan-down",
    "v": "view-cycle",
    "q": "layer-aircraft", "f": "layer-vessels", "x": "layer-hex", "r": "layer-rings",
    "g": "layer-grid", "l": "layer-alerts", "p": "layer-spoof", "k": "layer-heat",
    "Enter": "alert-detail", "Escape": "alert-close", "Tab": "alert-next",
    "y": "pb-toggle", "t": "trend", "e": "export-geojson", "i": "ingest", "b": "controls", "o": "settings", "n": "sensors", "u": "debug", "z": "atc", "j": "owner-filter", "m": "map-menu", "?": "help",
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
    if (k === "u" && e.shiftKey) return "heat-smooth";
    if (k === "e" && e.shiftKey) return "export-kml";
    if (k === "h" && e.shiftKey) return "home-set";
    if (k === "r" && e.shiftKey) return "report-archive";
    if (k === "d" && e.shiftKey) return "daily-report";
    if (k === "c" && e.shiftKey) return "cases";
    if (k === "l" && e.shiftKey) return "quality";
    if (k === "g" && e.shiftKey) return "wizard";
    if (k === "s" && e.shiftKey) return "layer-rinex";
    if (k === "f" && e.shiftKey) return "layer-radio";
    if (k === "m" && e.shiftKey) return "radio-player";
    if (k === "t" && e.shiftKey) return "layer-tracks";
    if (k === "n" && e.shiftKey) return "labels";
    if (k === "p" && e.shiftKey) return "layer-jamsites";
    if (k === "o" && e.shiftKey) return "jamsites-edit";
    if (k === "j" && e.shiftKey) return "vs-type-cycle";
    if (k === "a" && e.shiftKey) return "radio-min-all";
    if (k === "Tab" && e.shiftKey) return "alert-prev";
    if (state.playback.active) {
      if (PB_KEYMAP[k]) return PB_KEYMAP[k];
      if (k === "i") return null; // no live ingest while reviewing history
    }
    return KEYMAP[k] || null;
  }
  const NO_PREVENT = new Set(["zoom-1", "zoom-2", "zoom-3", "zoom-4", "zoom-5", "zoom-6", "zoom-region", "zoom-in", "zoom-out", "home", "alert-detail", "alert-close"]);

  window.addEventListener("keydown", (e) => {
    if (state.homeDlg || state.setDlg || state.snDlg) {
      if (e.key === "Escape" && !e.defaultPrevented) {
        e.preventDefault();
        if (state.snDlg) closeSensors();
        else if (state.setDlg) closeSettings();
        else closeHomeDialog();
      }
      return;
    }
    if (e.key === "Escape" && e.shiftKey) {
      e.preventDefault();
      if (window.STV40) window.STV40.closeAllCards();
      return;
    }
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
    ctlEl.style.left = snapPx(p.x) + "px";
    ctlEl.style.top = snapPx(p.y) + "px";
    state.controlsPos = p;
    if (save) lsSet(CTL_POS_KEY, JSON.stringify(p));
  }
  /* REGLAGE: a button whose longest word does not fit its column spans two columns instead of
     breaking the word (REFERENSSTATIONER, LÄGESSTATISTIK, ...); re-checked on open and resize. */
  function fitReglage() {
    if (!ctlEl || ctlEl.classList.contains("hidden")) return;
    ctlEl.querySelectorAll(".reglage-grid button.autowide").forEach((b) => b.classList.remove("wide", "autowide"));
    ctlEl.querySelectorAll(".reglage-grid button").forEach((b) => {
      const l = b.querySelector(".lbl");
      if (l && !b.classList.contains("wide") && l.scrollWidth > l.clientWidth + 1) b.classList.add("wide", "autowide");
    });
  }
  window.addEventListener("resize", () => requestAnimationFrame(fitReglage));
  if (ctlEl && typeof ResizeObserver === "function") new ResizeObserver(() => fitReglage()).observe(ctlEl);  // also when shown by other code
  if (document.fonts) {  // label widths change when the web font arrives
    document.fonts.ready.then(() => fitReglage());
    document.fonts.addEventListener && document.fonts.addEventListener("loadingdone", () => fitReglage());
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
    if (state.controls) { fitReglage(); requestAnimationFrame(fitReglage); }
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
      case "close-cards": return !!(window.STV40 && window.STV40.cardsOpen && window.STV40.cardsOpen() > 0);
      case "layer-aircraft": return L.aircraft;
      case "layer-vessels": return L.vessels;
      case "labels": return !!state.labels;
      case "vs-type-all": return state.vsHidden.size === 0;
      case "layer-hex": return L.hex;
      case "layer-tracks": return L.tracks;
      case "radio-min-all": return !!(window.STV40 && window.STV40.radioStates && window.STV40.radioStates().some((s) => s.min));
      case "layer-rings": return L.rings;
      case "layer-grid": return L.grid;
      case "layer-alerts": return L.alerts;
      case "layer-spoof": return L.spoof;
      case "layer-heat": return L.heat;
      case "pb-toggle": return pb.active;
      case "pb-play": return pb.active && pb.playing;
      case "trend": return state.trend;
      case "help": return state.help;
      case "settings": return !!state.setDlg;
      case "sensors": return !!state.snDlg;
      case "alert-detail": return !!state.selectedId;
      default:
        if (id.startsWith("vs-type-") && VS_TYPES.includes(id.slice(8))) return !state.vsHidden.has(id.slice(8));
        if (window.STV40 && window.STV40.pressed) {
          const v = window.STV40.pressed(id);
          if (v !== undefined) return v;
        }
        return null; // momentary button
    }
  }
  function controlDisabled(id) {
    if (PB_ONLY.has(id)) return !state.playback.active;
    if (id === "ingest") return state.playback.active;
    return false;
  }
  /* Topbar window buttons are toggles too: lit (aria-expanded + .active) exactly while their window is open. */
  function paintTopbar() {
    const dr = document.getElementById("dr-win");
    const want = {
      "settings-btn": !!state.setDlg, "sensors-btn": !!state.snDlg, "reglage-btn": !!state.controls,
      "help-btn": !!state.help, "dr-btn": !!dr && !dr.classList.contains("hidden"),
    };
    Object.keys(want).forEach((id) => {
      const b = document.getElementById(id);
      if (!b) return;
      const v = want[id] ? "true" : "false";
      if (b.getAttribute("aria-expanded") !== v) b.setAttribute("aria-expanded", v);
      if (b.classList.contains("active") !== want[id]) b.classList.toggle("active", want[id]);
    });
  }
  function paintControls() {
    paintTopbar();
    if (!ctlEl || !state.controls) return;
    ctlEl.querySelectorAll("button[data-act]").forEach((btn) => {
      const id = btn.dataset.act;
      const on = controlActive(id);
      if (on !== null) {
        const want = on ? "true" : "false";
        if (btn.getAttribute("aria-pressed") !== want) btn.setAttribute("aria-pressed", want);
        if (btn.classList.contains("on") !== !!on) btn.classList.toggle("on", !!on);
        if (btn.classList.contains("active") !== !!on) btn.classList.toggle("active", !!on);
      }
      const dis = controlDisabled(id);
      if (btn.disabled !== dis) btn.disabled = dis;
    });
    setText("ctl-play-label", state.playback.playing ? "PAUSA" : "SPELA");
    setText("ctl-speed-label", "HAST " + state.playback.speed + "×");
    setText("ctl-ring-label", state.ringMode === "map" ? "RINGCENTRUM: KARTA" : "RINGCENTRUM: " + TERMS.place);
    setText("ctl-home-label", "ANGE " + TERMS.place + " (NU: " + String(home().name || "").toUpperCase() + ")");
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
  function pbFmtFull(ms) {
    if (!ms) return "--";
    const d = new Date(ms);
    return d.toISOString().replace("T", " ").replace(".000Z", " UTC").replace("Z", " UTC");
  }
  function paintPlayback() {
    const pb = state.playback;
    setText("pb-state", pb.playing ? "SPELAR" : "PAUS");
    setClass("pb-state", pb.playing ? "pb-state on" : "pb-state");
    setText("pb-speed", pb.speed + "×");
    setText("pb-time", pbFmtFull(pb.clock || (pb.frameTs && tsMs(pb.frameTs))));
    setText("pb-frame", `${pb.frames.length ? pb.idx + 1 : 0}/${pb.frames.length}`);
    const slider = document.getElementById("pb-slider");
    if (slider && pb.frames.length) {
      // smooth position between frames according to the playback clock
      const i = pb.idx, t0 = tsMs(pb.frames[i]), t1 = tsMs(pb.frames[Math.min(pb.frames.length - 1, i + 1)]) || t0;
      const frac = (t1 > t0) ? Math.min(1, Math.max(0, (pb.clock - t0) / (t1 - t0))) : 0;
      const max = Math.max(0, pb.frames.length - 1);
      if (String(slider.max) !== String(max)) slider.max = String(max);
      const v = (i + frac).toFixed(3);
      if (document.activeElement !== slider && slider.value !== v) slider.value = v;
    }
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
      setVessels(fr.vessels);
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
    pb.anchorWall = null;
  }
  function cycleSpeed() {
    const pb = state.playback;
    pb.speed = PB_SPEEDS[(PB_SPEEDS.indexOf(pb.speed) + 1) % PB_SPEEDS.length];
    if (pb.playing) { pb.anchorClock = pb.clock; pb.anchorWall = performance.now(); }
  }
  function playbackTick() {
    const pb = state.playback;
    if (!pb.active) return;
    if (pb.playing && pb.frames.length) {
      const wall = performance.now();
      if (pb.anchorWall == null) { pb.anchorWall = wall; pb.anchorClock = pb.clock; }
      pb.clock = pb.anchorClock + (wall - pb.anchorWall) * pb.speed;
      const lastTs = tsMs(pb.frames[pb.frames.length - 1]);
      if (pb.clock >= lastTs) { pb.clock = lastTs; pb.playing = false; pb.anchorWall = null; }
      let idx = pb.idx;
      while (idx + 1 < pb.frames.length && tsMs(pb.frames[idx + 1]) <= pb.clock) idx++;
      while (idx > 0 && tsMs(pb.frames[idx]) > pb.clock) idx--;
      if (idx !== pb.idx) loadFrame(idx);
    } else {
      pb.anchorWall = null;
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

  document.querySelectorAll("#status-bar > span[id]").forEach((el) => { if (el.id !== "st-hint" && el.textContent) setText(el, el.textContent); });
  window.STV = { jamStatus, recomputeHeat, loadTracks, pickFeature, anchorBox, unanchorBox, placeAnchors, statusFull, fitStatus, VIEWS, VIEW_LABEL, map, state, home, setView, cycleView, setRange, ACTIONS, runAction, setControlsOpen, hoverHtml, setRingMode, regionView, openHomeDialog, openCtxMenu, openSettings, closeSettings, openSensors, closeSensors, sensorHere, setPlayback, stepPlayback, togglePlay, cycleSpeed, loadFrame, playbackTick, paintClock, paintPlayback, tsMs, ownerPass, cycleOwnerFilter, setSensors, sensorLabels, fmtSource, openCtxAtCenter };
  window.dispatchEvent(new Event("stv:ready"));
})();

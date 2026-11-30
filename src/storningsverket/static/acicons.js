/* Störningsverket – flygplanssymboler som vektorer (SVG-banor på en 40×40-ruta, nosen uppåt).
 * Samma former används i C2 (ritas till bitmapp i exakt visningsstorlek × skärmens pixeltäthet,
 * så de är skarpa vid alla zoomnivåer och på HiDPI) och i RUTNÄT/DELAD (inline-SVG).
 * Kantfärg: grön = normal, orange = GNSS-störd. Fyllnad: civil / militär / statlig.
 */
(function () {
  const poly = (pts) => "M" + pts.map((p) => p.join(",")).join("L") + "Z";
  const SHAPES = {
    heavy: poly([[20, 2], [22.5, 6], [23, 15], [38, 24], [38, 27], [23, 22], [22.5, 31], [28, 35], [28, 37.5], [20, 35.5], [12, 37.5], [12, 35], [17.5, 31], [17, 22], [2, 27], [2, 24], [17, 15], [17.5, 6]]),
    jet: poly([[20, 3], [21.8, 7], [22, 15], [35, 23], [35, 25.5], [22, 21.5], [21.6, 30], [26, 33.5], [26, 35.5], [20, 34], [14, 35.5], [14, 33.5], [18.4, 30], [18, 21.5], [5, 25.5], [5, 23], [18, 15], [18.2, 7]]),
    bizjet: poly([[20, 5], [21.4, 9], [21.6, 17], [31, 23], [31, 25], [21.6, 22], [22.8, 27], [22.4, 30], [26, 33], [26, 34.5], [20, 33.5], [14, 34.5], [14, 33], [17.6, 30], [17.2, 27], [18.4, 22], [9, 25], [9, 23], [18.4, 17], [18.6, 9]]),
    prop: poly([[20, 4], [21.5, 8], [21.5, 14], [36, 15], [36, 19], [21.5, 19.5], [21, 30], [26.5, 31], [26.5, 34], [20, 34], [13.5, 34], [13.5, 31], [19, 30], [18.5, 19.5], [4, 19], [4, 15], [18.5, 14], [18.5, 8]]),
    heli: "M14,17A6,8.5 0 1,1 26,17A6,8.5 0 1,1 14,17Z M21.2,24.5L21,36L25,37.5L25,39L15,39L15,37.5L19,36L18.8,24.5Z",
    glider: poly([[20, 6], [21, 9], [21, 16], [39, 17.5], [39, 19.5], [21, 19.5], [20.7, 31], [24, 32], [24, 33.5], [16, 33.5], [16, 32], [19.3, 31], [19, 19.5], [1, 19.5], [1, 17.5], [19, 16], [19, 9]]),
    uav: poly([[20, 13], [27, 7], [30, 10], [24, 17], [24, 23], [30, 30], [27, 33], [20, 27], [13, 33], [10, 30], [16, 23], [16, 17], [10, 10], [13, 7]]),
    mil: poly([[20, 2], [21.6, 9], [22, 16], [34, 30], [34, 32.5], [22.5, 29], [23.5, 35], [20, 34], [16.5, 35], [17.5, 29], [6, 32.5], [6, 30], [18, 16], [18.4, 9]]),
    ground: poly([[14, 10], [26, 10], [26, 30], [14, 30]]),
    unknown: poly([[20, 6], [29, 20], [20, 34], [11, 20]]),
  };
  const EXTRA = { heli: "M7,7L33,27M33,7L7,27" }; // rotor, stroke only
  const STROKE = { n: "#7cff6b", d: "#ff7a18" };
  const FILL = { civ: "rgba(10,28,14,0.92)", mil: "rgba(92,14,36,0.95)", gov: "rgba(12,44,86,0.95)" };
  const OWNER_STROKE = { civ: null, mil: "#ff5c8a", gov: "#5cb8ff" };
  const OWNER_LABEL = { civ: "Civil", mil: "Militär", gov: "Statlig" };
  const CLASSES = Object.keys(SHAPES);

  function colours(state, owner) {
    // Degraded (GNSS) always shows orange; otherwise military/government get their own outline.
    const stroke = state === "d" ? STROKE.d : OWNER_STROKE[owner] || STROKE.n;
    return { stroke, fill: FILL[owner] || FILL.civ };
  }
  // Draw on a 2D canvas context at css size `px` and density `dpr` (crisp: no later scaling).
  function draw(ctx, kind, state, owner, px, dpr) {
    const k = (px * dpr) / 40;
    const c = colours(state, owner);
    ctx.save();
    ctx.setTransform(k, 0, 0, k, 0, 0);
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    const p = new Path2D(SHAPES[kind] || SHAPES.unknown);
    ctx.fillStyle = c.fill;
    ctx.fill(p);
    ctx.strokeStyle = c.stroke;
    ctx.lineWidth = (40 / px) * 1.1; // ~1 css px outline at every size
    ctx.stroke(p);
    if (EXTRA[kind]) { ctx.lineWidth = ctx.lineWidth * 0.9; ctx.stroke(new Path2D(EXTRA[kind])); }
    ctx.restore();
  }
  function svg(kind, state, owner, px, rotation) {
    const c = colours(state, owner);
    const sw = (40 / px) * 1.1;
    const extra = EXTRA[kind] ? `<path d="${EXTRA[kind]}" fill="none" stroke="${c.stroke}" stroke-width="${sw * 0.9}" stroke-linecap="round"/>` : "";
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${px}" height="${px}" viewBox="0 0 40 40" shape-rendering="geometricPrecision" style="transform:rotate(${Number(rotation) || 0}deg)">` +
      `<path d="${SHAPES[kind] || SHAPES.unknown}" fill="${c.fill}" stroke="${c.stroke}" stroke-width="${sw}" stroke-linejoin="round"/>${extra}</svg>`;
  }
  window.STV_ICONS = { SHAPES, CLASSES, STROKE, FILL, OWNER_STROKE, OWNER_LABEL, colours, draw, svg };
})();

/* Störningsverket – centrala benämningar i gränssnittet.
 * Ändra här (en rad) så slår det igenom i REGLAGE, menyer, dialoger, statusrad och hjälp.
 * Element i index.html med data-t="nyckel" får sin text härifrån; data-t-title="mall med {nyckel}" ger title-attribut.
 */
window.STV_TERMS = {
  place: "PEJLPLATS", placeLc: "pejlplats", placeDef: "pejlplatsen",
  sensor: "SENSOR", sensorLc: "sensor", sensors: "SENSORER", sensorsLc: "sensorer",
  sensorPlace: "SENSORPLATS", sensorPlaceLc: "sensorplats",
  closeAllCards: "STÄNG MÅLRUTOR",
  statsPanel: "LÄGESSTATISTIK",
  mapViews: "KARTLÄGE", // rubrik över C2 / RUTNÄT / DELAD i topplisten
};
(function applyTerms() {
  const T = window.STV_TERMS;
  const fill = (s) => String(s).replace(/\{(\w+)\}/g, (m, k) => (k in T ? T[k] : m));
  function run() {
    document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = fill(el.getAttribute("data-t").includes("{") ? el.getAttribute("data-t") : "{" + el.getAttribute("data-t") + "}"); });
    document.querySelectorAll("[data-t-title]").forEach((el) => { el.title = fill(el.getAttribute("data-t-title")); });
  }
  window.STV_T = fill;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run); else run();
})();

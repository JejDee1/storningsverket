# Öppen dagsrapport

Varje UTC-dygn kan STV skriva en öppen, spårbar rapport — inte bara skärmdumpar. Inget postas någonstans automatiskt.

## Filer

`data/reports/ÅÅÅÅ-MM-DD/` (installerad version: `%LOCALAPPDATA%\Storningsverket\data\reports\…`):

| Fil | Innehåll |
| --- | --- |
| `stv-<dag>.geojson` | Röda och gula H3-celler under dygnet (starkaste bucket, första/sista tid), spoofing-händelser som punkter och dygnets troligaste störkälla (topp i sannolikhetskartan, med 50/90 %-yta). Öppnas direkt i QGIS eller geojson.io. |
| `stv-<dag>.csv` | Samma händelser som rader: `typ, tid_forsta_utc, tid_senaste_utc, lat, lon, h3_cell, niva, max_pct_bad, antal, icao, anrop, prioritet, avstand_km, bring_grader, detalj`. UTF-8, kommaseparerad. |
| `sammanfattning-<dag>.txt` | Kort svensk text: underlag, störning, spoofing, trolig störkälla, korsvalidering. |
| `bluesky-<dag>.txt` | Färdig posttext på högst 300 tecken (Bluesky-gränsen) med länk till repot och `#GNSS #GPSJAM`. |
| `rapport-<dag>.json` | Maskinläsbar sammanfattning, inklusive båda texterna. |

## Skapa

- **Automatiskt:** när `serve` körs skrivs gårdagens rapport en gång, kort efter midnatt UTC (kontroll var tionde minut). Stäng av med `reports.auto: false`.
- **Manuellt:** `stv report` (gårdagen) eller `stv report --date 2026-11-29`.
- **API:** `POST /api/reports/<dag>` skriver, `GET /api/reports` listar, `GET /api/reports/<dag>` ger JSON och `GET /api/reports/<dag>/<fil>` laddar ner en fil.

## Posta (manuellt)

Bluesky-texten är bara ett utkast. STV har inget konto, ingen inloggning och ingen kod som postar. Vill du publicera: kopiera texten, granska den och posta själv — eller bygg en separat bot enligt planen i [x-bot.md](x-bot.md) efter ett eget beslut. Kom ihåg att det är indikationer i öppen data, inte bekräftade händelser.

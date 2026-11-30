# Visuell stil — C2-/radaryta

Dashboarden är en civil, mörk lägesbild inspirerad av *allmänna* nattoperatörskonsoler, inte en kopia av ett officiellt Försvarsmaktssystem. Inga kronor, heraldiska vapen, förbandstecken eller officiella logotyper används. Färg- och typval är våra egna. Bakgrunden till de *interaktionsprinciper* som motiverar layouten finns i [forsvarsmakten-ui.md](forsvarsmakten-ui.md).

**Endast mörkt läge.** Det finns ingen ljustema-växling.

## Palett

| Token | Hex | Användning |
| --- | --- | --- |
| `--bg` | `#070908` | Sid- och kartbakgrund, nästan svart kol |
| `--bg-elev` | `#0C100E` | Topplist och statusrad |
| `--panel` | `#101411` | Sidopaneler (larm, måldata) |
| `--panel-edge` | `#1A2620` | Panelkanter |
| `--line` | `#1E3A28` | Inre avdelare |
| `--grid` | `rgba(80, 200, 140, 0.16)` | Tunt rutnät över kartan |
| `--cyan` | `#3DFFC8` | Primär accent, svepline, hemposition, rubriker |
| `--green` | `#7CFF6B` | Friska luftfartyg, feed OK |
| `--green-dim` | `#2A6B3A` | Grön hex-kontur |
| `--amber` | `#F5A623` | P2, varning, räknare |
| `--orange` | `#FF7A18` | Degraderade mål, röd hex (störning) |
| `--p1` | `#FF8A3D` | P1-larm, vänsterkant (utan blink) |
| `--p3` | `#7A8F70` | P3, nedtonat |
| `--text` | `#D4E8D6` | Primär text |
| `--text-dim` | `#6A8A72` | Etiketter, klockprefix |
| `--danger` | `#E85D4C` | Feedfel |

Kartstil: egen MapLibre-stil mot OpenFreeMap vektorkakor (`https://tiles.openfreemap.org/planet`), omfärgad till kolgrön natt — inte en ljus OSM-karta och inte officiell militär geodata.

## Typografi

- **IBM Plex Mono** (SIL Open Font License), via Google Fonts, med fallback `ui-monospace`, Cascadia Mono, Consolas.
- Vikt 400 löptext, 500–600 rubriker och anropssignal.
- Ingen variabeldisplay-font, inga seriffer, inga ikonfontar som låtsas vara truppslag.

## Komponenter

- **Top-HUD:** systemsignal till vänster, UTC + europeisk/Stockholm-lokal tid till höger.
- **Larmlista:** prioritet P1/P2/P3, vänsterkant i prioritetens färg, ingen blink eller strobe. P1 tar starkare kontrast och tjockare kant.
- **Kartyta:** mörk bas, avståndsringar runt hemposition, ev. svepline, tunt kors i bildcentrum.
- **Måldata-panel:** nyckel/värde i monovidd, MGRS, bäring och avstånd från hem.
- **Statusrad (alltid synlig):** feedhälsa, senaste uppdatering, antal luftfartyg, degraderade, larm, aktiva lager.
- **Hörnavläsningar:** pekarens lat/lon + MGRS (nedre vänster); hem, bäring, avstånd (nedre höger).
- **Hjälpöverlägg:** `?`, samma typografi, cyan ram.

## Layout

Grid: 44 px topp, 28 px statusrad, vänsterpanel 280 px, högerpanel 300 px, karta i mitten. På smal skärm staplas panelerna vertikalt. Karta och paneler delar samma vänsterkantlogik — inga flytande färgglada kort.

Zoomförval `1`–`5` sätter synlig radie 5 / 20 / 50 / 100 / 200 km centrerat på `home` (Fotskäl om inget annat angetts). Aktiv ring ritas starkare än övriga förval.

## Gör

- Håll bakgrunden nästan svart; använd cyan/grönt för *system* och bärnsten/orange för *mål och larm*.
- Håll text i den neutrala gröna skalan, inte neon på brödtext.
- Ge alltid UTC och lokal tid samtidigt.
- Visa osäkerhet och källstatus i statusraden.
- Behåll tangentbordsvägen som förstahandsval.

## Gör inte

- Ljust tema, vita bakgrander, material-skuggor eller avrundade “appkort”.
- Officiella Försvarsmakts- eller Saab-logotyper, kronor, heraldiska vapen, förbandsmärken.
- Blinkande/strobande larm (även för P1).
- Påhittade klassificeringsstämplar (HEMLIG, HEMLIG/AVGRÄNSAD, osv.).
- Påstående att detta är ett tjänstesystem, StriC-klient eller Giraffe-HMI.

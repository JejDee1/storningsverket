<p align="center"><img src="docs/brand/lockup-horizontal-dark.png" alt="Störningsverket" width="560"></p>

# Störningsverket – Pejl m/26

Kortnamn: **STV**.

Lokal, öppen plattform för att upptäcka GNSS-störning utifrån **gratis** ADS-B-data (och senare AIS). Inte ett officiellt system och inte knutet till Försvarsmakten.

Allt är avsett att köras på **en vanlig Windows-PC** (t.ex. i Fotskäl), med SQLite på disk och en dashboard på [http://127.0.0.1:8000](http://127.0.0.1:8000). Ingen molntjänst, ingen Raspberry Pi, ingen radiohårdvara och inga betal-API:er krävs.

## Ladda ner

Du behöver **inte** installera Python eller Inno Setup. Hämta den färdiga Windows-versionen från [senaste utgåvan](https://github.com/JejDee1/storningsverket/releases/latest):

1. Ladda ner **StorningsverketPejl-Setup-0.3.1.exe**.
2. Dubbelklicka på filen. Om Windows SmartScreen varnar: välj *Mer information* och sedan *Kör ändå*.
3. Installera (ingen administratör behövs). Starta **Störningsverket – Pejl m/26** från Start-menyn.
4. Instrumentpanelen öppnas på [http://127.0.0.1:8000](http://127.0.0.1:8000).
5. Konfiguration, databas och loggar ligger i `%LOCALAPPDATA%\Storningsverket`.

Som alternativ finns den portabla zip-filen **StorningsverketPejl-portable-0.3.1.zip**. Packa upp hela mappen och dubbelklicka på `StorningsverketPejl.exe` — exe-filen fungerar inte ensam utan katalogen `_internal`.

Utvecklare som vill bygga från källkod: se [docs/windows-installer.md](docs/windows-installer.md).

The English description follows the Swedish sections below.

## Krav

Om du kör den färdiga `.exe`-filen från [utgåvan](https://github.com/JejDee1/storningsverket/releases/latest) behövs ingen Python-installation. För körning från källkod:

- Windows 10/11 (eller Linux/macOS). Python **3.11+** från [python.org](https://www.python.org/downloads/) — kryssa i *Add python.exe to PATH* vid installationen.
- Nätverk utåt för att hämta ADS-B: `adsb.fi` open data som primärkälla (1 req/s, ingen nyckel), med reserv `adsb.lol` (håll under ~500 anrop/dygn) och `airplanes.live`. Valfri anonym OpenSky som komplement. Flightradar24 används inte.
- Valfritt: en lokal `readsb`/`tar1090`-feeder om du redan har en.

**Ingen SDR, HackRF, RTL-dongle eller IQ-fil används.** Multi-GNSS-band analyseras i senare milstolpar enbart som mjukvaruinferens från ADS-B/AIS-mönster, med tydliga konfidensgränser.

## Starta på Windows

```powershell
git clone https://github.com/JejDee1/storningsverket.git
cd storningsverket
# Första gången: kopiera config och skapa venv
Copy-Item config.example.yaml config.yaml
.\scripts\start.ps1
```

Öppna [http://127.0.0.1:8000](http://127.0.0.1:8000). Avsluta med `Ctrl+C` eller:

```powershell
.\scripts\stop.ps1
```

Vill du starta vid inloggning (Task Scheduler, inte systemd):

```powershell
.\scripts\register-task.ps1
```

Manuellt, utan skript:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m storningsverket ingest-adsb --once
.\.venv\Scripts\python.exe -m storningsverket ingest-ais --once
.\.venv\Scripts\python.exe -m storningsverket serve
```

## Sökvägar (lokalt)

| Vad | Standard (relativt projektroten) |
| --- | --- |
| Konfiguration | `config.yaml` (kopiera från `config.example.yaml`) eller miljövariabeln `STV_CONFIG` |
| Datakatalog | `data/` eller `STV_DATA_DIR` |
| SQLite | `data/stv.sqlite` |
| PID-fil | `data/stv.pid` |
| Pejlplats / avståndsringar | `home` i config, standard Fotskäl 57.70°N 12.40°E |

Docker (`Dockerfile`, `docker-compose.yml`) finns som **valfritt** alternativ, inte som rekommenderad körning.

## Dashboard (kort)

Mörk C2-/radar-yta, tangentbordsstyrd. `1`–`6` zoomar 5/20/50/100/200/500 km runt pejlplatsen, `7` visar hela bevakningsområdet (REGION) och `C` växlar ringcentrum mellan pejlplatsen (Fotskäl) och kartans mitt. Pilar och `W`/`A`/`S`/`D` panorerar, `H` pejlplats, `Tab` bladlar larm, `Enter` detalj, `Esc` tillbaka. `?` eller knappen `?` intill vyväxlaren öppnar hjälprutan. **Utan tangentbord:** knappen **REGLAGE** intill vyväxlaren (eller tangenten `B`) öppnar en flyttbar knappanel med *alla* tangentbordsfunktioner — se nedan. Statusraden visar feedhälsa, senaste uppdatering, luftfartyg (`AC`), fartyg (`VS`) och larmantal. Larmnivåer: **P1** (röd hex), **P2** (gul hex), **P3** (enskilt luftfartyg) — utan blink.

**Vyväxling:** en segmenterad kontroll i mitten av topplisten (C2 / RUTNÄT / DELAD) och tangenten `V` stegar mellan lägena. C2 är den militärinspirerade radarytan (ringar, H3-hex, NIC-flaggade luftfartyg). RUTNÄT är den alternativa Leaflet-vyn (rutnätsvy med GPSJAM-liknande andel störda flygplan: rektangulärt rutnät, flygplanssilhuetter, tidsfönster). DELAD visar båda sida vid sida med synkad mitt och zoom. `F` växlar AIS-fartygslagret i C2-vyn.

**REGLAGE (knappanel, v0.2.1):** ett eget flytande fönster med stora knappar för allt som annars görs med tangentbordet, så att mus eller pekskärm räcker:

- **VY** — C2, RUTNÄT, DELAD, VÄXLA VY (`V`)
- **ZOOM** — 5/20/50/100/200/500 KM (`1`–`6`), REGION (`7`), ZOOMA IN (`+`), ZOOMA UT (`-`), PEJLPLATS (`H`), RINGCENTRUM: PEJLPLATS / KARTA (`C`), ANGE PEJLPLATS (`Shift+H`), PEJLPLATS: FOTSKÄL (STANDARD)
- **PANORERA** — UPP, VÄNSTER, HÖGER, NER (pilar, `W`/`A`/`S`/`D`)
- **LAGER** — LUFTFARTYG (`Q`), FARTYG (AIS) (`F`), H3-HEX (`X`), RINGAR (`R`), SVEP / RUTNÄT (`G`), LARMMARKÖRER (`L`), SPOOFING (`P`), SANNOLIKHET (`K`), VISA: ALLA / MILITÄRA / STATLIGA / CIVILA (`J`), RÄKNA OM (`Shift+K`)
- **LARM OCH MÅL** — FÖREGÅENDE (`Shift+Tab`), NÄSTA (`Tab`), DETALJ (`Enter`), STÄNG (`Esc`)
- **UPPSPELNING** — HISTORIK (`Y`), SPELA/PAUSA (mellanslag), HAST 1×/10×/60× (`M`), FÖRSTA (`Home`), -10 STEG (`[`), -1 STEG (`,`), +1 STEG (`.`), +10 STEG (`]`), SISTA (`End`)
- **DATA** — HÄMTA NU (`I`), TREND (`T`), GEOJSON (`E`), KML (`Shift+E`), HJÄLP (`?`), SENSORER, INSTÄLLNINGAR (`O`)

Knapparna och tangenterna anropar samma funktioner, så av/på-lägen (lager, vy, zoomförval, uppspelning, trend, hjälp) visas alltid lika oavsett väg. Uppspelningsknapparna är gråa tills HISTORIK är på. Dra i rubriken för att flytta panelen; den håller sig inom fönstret och kommer ihåg både läge och om den var öppen (webbläsarens `localStorage`).

### Nytt i v0.3.2

- **Fartyg i hela Skandinavien.** Kystverkets öppna AIS-ström (Norges kust till Barents hav) gav 0 fartyg på grund av ett avkodningsfel (`!BSVDM`-rader kastades) – rättat, och anslutningen hålls nu öppen. aisstream.io (västkusten, Kattegatt, Danmark, Nordsjön) gav upp för tidigt eftersom tjänsten ofta tar 15–40 s att svara; nu väntar STV upp till 90 s och försöker igen inom en minut. Se [docs/ais.md](docs/ais.md).
- **AIS-status per källa:** fältet **AIS** i statusfältet (grönt/gult/rött, klicka för detaljer) och listan **AIS-KÄLLOR** i INSTÄLLNINGAR visar för varje källa om den levererar, antal fartyg och senaste fel.
- **DELAD:** C2 och RUTNÄT visar nu alltid samma mittpunkt och samma skala – även vid zoomnivåerna 1–7, H, piltangenterna och ringcentrering, och när du drar eller zoomar i RUTNÄT.

### Nytt i v0.3.1

- **PEJLPLATS** (tidigare ”hem”): högerklicka på kartan → **Ange pejlplats här**, eller Shift+H / REGLAGE → ANGE PEJLPLATS. Gäller direkt och sparas i `%LOCALAPPDATA%\Storningsverket\config.yaml`. Se [docs/home.md](docs/home.md).
- **INSTÄLLNINGAR** (`O`, knapp i topplisten och REGLAGE): AIS-nycklar för aisstream.io, BarentsWatch och AISHub – testa, spara, ta bort – sparade lokalt och maskerade. Miljövariabeln `AISSTREAM_API_KEY` fungerar som förut.
- **Egna sensorer** (valfritt): ADS-B från readsb/dump1090 (BEAST 30005, SBS 30003, aircraft.json) och AIS NMEA över TCP/UDP (AIS-catcher, rtl-ais), med anslutningstest, statusrad och sammanslagning med nätkällorna. Varje sensor har en **sensorplats** (standard: samma som pejlplats) som kan sättas med högerklick på kartan, och visas på kartan i alla vyer. Se [docs/sensorer.md](docs/sensorer.md).
- **Militära och statliga flygplan** färgas (mörkröd/rosa resp. mörkblå/blå) och kan filtreras med `J`.
- **Skarpa flygplanssymboler**: vektorsiluetter i rätt storlek för skärmens DPI, i C2 och RUTNÄT/DELAD.
- **Bara den svartvita mörka logotypen**, som vektor (SVG) – skarp i alla skärmskalor – i topplisten, hjälprutan, RUTNÄT-/DELAD-panelen och installationsprogrammet. Se [docs/brand.md](docs/brand.md).
- WASD-panorering (`A` = vänster; flygplanslagret ligger nu på `Q`).
- REGLAGE, hjälp och övriga paneler ligger alltid överst, även i RUTNÄT och DELAD.
- Genvägen på skrivbordet och i Start-menyn har programikonen (tidigare blev den en mapp).

### Nytt i v0.3

| Funktion | Kort | Tangent | Dokument |
| --- | --- | --- | --- |
| Hela Östersjöregionen | ADS-B och AIS över 53–71,5° N, 4–32° Ö (Norden, Baltikum, Skagerrak, Bottenviken, Finska viken) i stället för 250 NM runt Fotskäl. Fotskäl är fortfarande hem. | `6` (500 km), `7` (REGION) | [docs/coverage.md](docs/coverage.md) |
| Infokort vid hovring | Håll muspekaren över ett flygplan eller fartyg – i C2, RUTNÄT och DELAD – för typ (t.ex. ”A320 – Airbus A320”), registrering, anrop, operatör, höjd, fart, kurs, squawk, NIC/NACp och källa, respektive namn, fartygstyp på svenska, MMSI, flagga, anrop/IMO, fart, kurs och destination. Tryck/klick låser kortet (pekskärm). | mus/tryck, `Esc` | [docs/style.md](docs/style.md) |
| Flygplanssymboler | Siluetter efter typ (tungt, jet, affärsjet, propeller, helikopter, segel, UAV, militärt, markfordon, okänt), roterade efter kurs. Grön/orange kontur som tidigare. | — | hjälprutan (`?`) |
| Ringcentrum | Ringar, svep och BRG/RNG antingen fast på pejlplats (PEJLPLATS) eller efter kartans mitt (KARTA). Sparas i webbläsaren, visas i statusraden. | `C` | [docs/style.md](docs/style.md) |
| Fartyg i RUTNÄT | AIS-fartyg visas nu också i den alternativa vyn. | — | — |
| Ny logotyp och ikon | Programikon, installationsbilder och logotyp ur den officiella logotypöversikten. | — | [docs/brand.md](docs/brand.md) |

### Nytt i v0.2

| Funktion | Kort | Tangent | Dokument |
| --- | --- | --- | --- |
| Spoofing-detektion | Separat från störning: positionshopp, omöjlig fart, NIC OK men inkonsekvent position, cirkelmönster, flera flygplan på samma falska position. Egen larmklass och rosa kartlager. | `P` | [docs/spoofing.md](docs/spoofing.md) |
| Inlärd NIC-baslinje | Per transponder (ICAO) och flygplanstyp i SQLite. Flaggar bara avvikelser; fast NIC &lt; 7 tills baslinjen är mogen. | — | [docs/confidence.md](docs/confidence.md) |
| Korsvalidering | Samma flygplan i adsb.fi och adsb.lol (urval, under adsb.lol:s dygnstak). Oense larm dämpas, konfidensen viktas. Statusrad `XS`. | — | [docs/confidence.md](docs/confidence.md) |
| Sannolikhetskarta | Störkällans position som sannolikhet per 10 km-ruta i stället för en punkt; 50/90 %-yta i statusraden. | `K`, `Shift+K` | [docs/papers.md](docs/papers.md) |
| Uppspelning | Historik ur SQLite med tidslinje, spela/pausa, steg och 1×/10×/60×. | `Y`, mellanslag, `,` `.` `[` `]` `Home` `End` `M` | [docs/style.md](docs/style.md) |
| Windows-notiser | P1-larm inom vald radie (standard 100 km) runt Fotskäl, även med panelen stängd. `stv notify-test` testar. | — | [docs/notifications.md](docs/notifications.md) |
| AIS aisstream.io | aisstream.io (gratis nyckel) – från v0.3 över hela bevakningsområdet. Nyckeln läggs i miljövariabeln `AISSTREAM_API_KEY` eller i din lokala config — aldrig i repot. | — | [docs/ais.md](docs/ais.md) |
| Öppen dagsrapport | GeoJSON, CSV, svensk sammanfattning och Bluesky-text (≤ 300 tecken) i `data/reports/`. Postas inte automatiskt. `stv report`. | — | [docs/daily-report.md](docs/daily-report.md) |

Se [docs/style.md](docs/style.md), [docs/forsvarsmakten-ui.md](docs/forsvarsmakten-ui.md) och [docs/architecture.md](docs/architecture.md).

## Design och källor

- [docs/adsb-architecture.md](docs/adsb-architecture.md) — ADS-B-pipeline, NIC/NACp, H3, lagring
- [docs/ais.md](docs/ais.md) — AIS från Digitraffic, Kystverket och aisstream.io (gratis nyckel)
- [docs/coverage.md](docs/coverage.md) — bevakningsområdet (hela Östersjöregionen), rutnät av ADS-B-frågor, gränser, lagringstid
- [docs/brand.md](docs/brand.md) — logotyp, färger och typsnitt
- [docs/home.md](docs/home.md) — pejlplats: var `config.yaml` ligger och hur pejlplatsen ändras
- [docs/sensorer.md](docs/sensorer.md) — INSTÄLLNINGAR: AIS-nycklar, egna sensorer och sensorplats, flygplansfärger
- [docs/papers.md](docs/papers.md) — artiklar, lokalisering, rättelser och syntetisk validering
- [docs/notam.md](docs/notam.md) — NOTAM-import och korrelation
- [docs/confidence.md](docs/confidence.md) — konfidensformel 0–1, NIC-baslinje och korsvalidering
- [docs/spoofing.md](docs/spoofing.md) — spoofing-detektion, skild från störning
- [docs/notifications.md](docs/notifications.md) — Windows-notiser för P1-larm
- [docs/daily-report.md](docs/daily-report.md) — öppen dagsrapport
- [docs/architecture.md](docs/architecture.md) — runtime-val (ingen MuCore), Windows-drift, modulgränser

Flaggning: NIC under den inlärda baslinjen (högst den fasta gränsen 7) eller NACp &lt; 8 räknas som degraderat när fältet finns; utan mogen baslinje gäller NIC &lt; 7. MLAT- och TIS-B-positioner exkluderas. Luftfartyg som aldrig rapporterar NIC räknas inte som vare sig bra eller dåliga. Hex-aggregering följer GPSJAM-formeln `100 * max(0, n_bad - 1) / (n_good + n_bad)`.

## CI (GitHub Actions)

En fri CI-workflow ligger som mall i [docs/github-actions-ci.yml](docs/github-actions-ci.yml). Den kunde inte checkas in under `.github/workflows/` med den OAuth-token som användes vid första pushen (saknar `workflow`-scope). Kopiera filen till `.github/workflows/ci.yml` i GitHub-gränssnittet, eller pusha den efter att repot har `workflow`-behörighet.

## Tester

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
```

---

# Störningsverket – Pejl m/26 (English)

A local, open GNSS-interference monitor built from **free** ADS-B data (AIS later). Not an official system and not affiliated with the Swedish Armed Forces.

Designed to run on a **standard Windows PC** (e.g. in Fotskäl, Sweden): local SQLite, dashboard at http://127.0.0.1:8000. No cloud, no Pi, no radio hardware, no paid APIs.

Install Python 3.11+ from python.org (add to PATH), then `.\scripts\start.ps1`. Stop with `Ctrl+C` or `.\scripts\stop.ps1`. Optional logon start: `.\scripts\register-task.ps1`. Docker is optional only.

Default home position for range rings is Fotskäl (57.70 N, 12.40 E), configurable in `config.yaml`. Data lives in `data/stv.sqlite`.

**No SDR / HackRF / RTL-SDR / IQ input.** The stack is Python, FastAPI, SQLite, MapLibre and free map tiles (OpenFreeMap). Interfaces between ingest, inference, storage, API and UI are kept modular. The dashboard switches between the C2 radar view, an alternate Leaflet grid view (GPSJAM-like share of degraded aircraft), and a synced side-by-side compare mode — `V` or the C2 / RUTNÄT / DELAD control in the top bar. `F` toggles the AIS vessel layer.

v0.2 adds: spoofing detection kept separate from jamming (`P`), a learned per-airframe/per-type NIC baseline, adsb.fi ↔ adsb.lol cross-source validation feeding the confidence score, a jammer probability heatmap (`K`), timeline playback from SQLite (`Y`), Windows toast notifications for P1 alerts near home, aisstream.io west-coast AIS (free key via `AISSTREAM_API_KEY`, never committed), and an open daily report (GeoJSON/CSV/Swedish summary/≤300-char Bluesky draft, never auto-posted).

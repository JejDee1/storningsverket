# Störningsverket: ADS-B-pipeline — arkitektur och dataflöde

Första designdokumentet för Störningsverket (Pejl m/26). Inspirerad av auonssons ARA. Målet i den här milstolpen är en körbar ingest + aggregering + karta på en lokal Windows-PC. Tekniska termer lämnas på engelska där det är praxis.

Fakta nedan är hämtade från öppna källor. Där något är ett *designval* (inte ett publicerat tröskelvärde) står det uttryckligen.

## Sammanfattning

Luftfartyg sänder i ADS-B ut NIC (Navigation Integrity Category) och NACp (Navigation Accuracy Category for Position). När många farkoster i samma område samtidigt rapporterar låg integritet/noggrannhet är det ett *tecken på möjlig GNSS-störning*, inte ett bevis. Pipelinen hämtar positioner från en fri v2-API (airplanes.live, reserv adsb.lol) eller lokal readsb, rensar MLAT/TIS-B, flaggar NIC &lt; 7 och ev. NACp &lt; 8, aggregerar unika ICAO-adresser per H3-cell och tidsfönster, lagrar i SQLite och visar resultatet på en lokal karta.

## Källor och ingest

### Källrotation (från milstolpe efter första dashboarden)

Standardordning, allt utan nyckel och utan Flightradar24:

1. Lokal `readsb`/`aircraft.json` om `adsb.readsb_url` är satt.
2. **adsb.fi open data** som primär nätkälla: `https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{nm}`, max 250 NM, **1 req/s**. Ogiltiga svar (400/401/403/404/429) räknas mot gränsen. Dokument: https://github.com/adsbfi/opendata — villkor: personligt, icke-kommersiellt bruk.
3. **adsb.lol** som reserv (samma v2-schema). Klienten håller sig under den rapporterade dygnskvoten 500 (`daily_limit` 450).
4. **airplanes.live** som ytterligare reserv (1 req/s, max 250 NM). Kan svara 403 tills projektet registrerats hos contact@airplanes.live.
5. Valfri **OpenSky** anonym ` /api/states/all` som komplement (`adsb.opensky: true`). Publik state-vektor saknar NIC/NACp; nya ICAO läggs till men skriver inte över integritetsfält från primärkällan. Minst 10 s mellan anrop.

Verifierat 2026-11-30 (Europe/Stockholm): `GET https://opendata.adsb.fi/api/v3/lat/57.70/lon/12.40/dist/250` svarade HTTP 200 med 128 luftfartyg (114 `adsb_icao`, 5 `mlat`, 6 med NIC < 7).

### airplanes.live

Den öppna v2-API:n är kompatibel med ADS-B Exchange v2 / readsb-fält. Dokumenterade endpoints i det arkiverade API-dokumentet inkluderar `/v2/point/{lat}/{lon}/{radius}` med radie i nautiska mil, **max 250 nm**, och **högst en begäran per sekund**. Exempelobjekt innehåller `hex`, `type`, `lat`, `lon`, `nic`, `rc`, `nac_p`, `nac_v`, `sil`, `sil_type`, `nic_baro`, `mlat`, `tisb`.

- Arkiverad dokumentation: https://github.com/airplanes-live/api-archive
- Sida som hänvisar till samma gränser: https://docs.opentakserver.io/_sources/adsb.md.txt
- Officiell docs-URL (svarade 500 vid åtkomst 2026-11-30): https://airplanes.live/api-docs/

**Observation 2026-11-30:** `https://api.airplanes.live/v2/point/55.7/15.0/150` svarade **403** med uppmaningen att mejla `contact@airplanes.live` och beskriva projektet. Klienten försöker airplanes.live först och faller sedan tillbaka på andra konfigurerade källor. Joel kan be om åtkomst; det är inte gjort härifrån.

### adsb.lol (fri reserv)

Samma v2-schema. Vid samma tidpunkt svarade `https://api.adsb.lol/v2/point/55.7/15.0/150` **200** med 58 luftfartyg. Svarshuvudet angav `x-ratelimit-limit: 500` per dygn, därför är standardintervallet 60 s när den källan används.

### Lokal readsb

wiedehopf/readsb skriver `aircraft.json` (typiskt en gång per sekund) eller serverar den via tar1090 (`/tar1090/data/aircraft.json`). Nycklar utelämnas om data saknas. Fält som pipelinen använder: `hex`, `type`, `lat`, `lon`, `nic`, `rc`, `seen_pos`, `nic_baro`, `nac_p`, `sil`, `mlat`, `tisb`, `lastPosition`, `gpsOkBefore`. I källkoden skrivs även `gpsOkLat` / `gpsOkLon` när GPS nyligen förlorats.

- https://github.com/wiedehopf/readsb/blob/dev/README-json.md
- `gpsOkBefore` är experimentellt och visas bara i 15 minuter efter förlorad/försämrad GPS.
- `lastPosition` används när aktuell `lat`/`lon` är äldre än 60 s.
- `hex` som börjar med `~` är icke-ICAO (t.ex. TIS-B).
- `type` kan vara `adsb_icao`, `mlat`, `tisb_icao`, m.fl.

### civ-adsb-ingest

Ingen publik typ med det namnet hittades (sökning 2026-11-30). Ingesten i det här repot är därför egen kod under `storningsverket.adsb`.

### Deduplicering

Unik nyckel är ICAO-hex (normaliserad till gemener). Flera källor i samma poll får inte räkna samma luftfartyg två gånger i en hex-cell: aggregeringen räknar unika `icao` per cell och tidsfönster.

## Normalisering

Gemensamt internt schema (urval): `ts`, `icao`, `source`, `msg_type`, `flight`, `lat`, `lon`, `alt_baro`, `nic`, `nac_p`, `sil`, `rc`, `gps_ok_before`, `excluded_reason`, `degraded`, `h3_cell`. Position tas från aktuella `lat`/`lon`, annars `lastPosition`.

## Flaggning (NIC &lt; 7 och NACp)

**Regulatorisk bakgrund (USA, inte en global interferensstandard):** 14 CFR § 91.227 kräver under normal ADS-B Out bland annat NIC motsvarande containmentsradie &lt; 0,2 NM och NACp motsvarande &lt; 0,05 NM, vilket i kategoritabellen är **NIC ≥ 7** och **NACp ≥ 8**. Liu m.fl. (2025) återger samma tabell och använder NIC som kvalitetsproxy eftersom NIC sänds i varje positionsmeddelande medan NACp sitter i mer sällsynt operational status.

- https://www.ecfr.gov/current/title-14/chapter-I/subchapter-F/part-91/subpart-C/section-91.227
- https://navi.ion.org/content/72/3/navi.716
- https://doi.org/10.33012/navi.716

**auonsson (offentlig metod, X, 30 mars 2024):** vid lokalisering av “Baltic Jammer” filtrerades punkter till **NIC 1–6** (låg navigeringskvalitet), geografiskt avgränsade, och endast första unika luftfartygsmeddelande per 3-timmarsperiod behölls. Data från airplanes.live. Tråd: https://threadreaderapp.com/thread/1774173721185382667.html och https://x.com/auonsson/status/1774173721185382667

**Designval i den här pipelinen:**

1. Uteslut positioner från **MLAT** (`type=mlat` eller `mlat` som listar `lat`/`lon`) och **TIS-B** (`type` som börjar med `tisb`, `hex` som börjar med `~`, eller `tisb` som listar position). De är inte egna GNSS-fixar.
2. Saknas `nic` helt (fältet utelämnat) räknas observationen som **integrity_unknown** — varken bra eller dålig. NIC = 0 *som rapporterat värde* är däremot låg integritet.
3. **Degraderad** om `nic < 7` eller, när `nac_p` finns, `nac_p < 8`.
4. `gpsOkBefore` från readsb är en extra ledtråd när NIC saknas.
5. Detta är *indikatorer*, inte bevis för störning (se GPSJAM:s egen brasklapp).

## Rumtid och H3

**GPSJAM** (https://gpsjam.org/faq): aggregerar 24 h i H3-celler (öppna datafiler är resolution 4). Färgband: grön om mer än 98 % rapporterade god noggrannhet; gul om 2–10 % låg; röd om mer än 10 % låg. Formel:

`percent_bad_aircraft = 100 * (num_bad_aircraft - 1) / (num_good_aircraft + num_bad_aircraft)`

Ett “dåligt” luftfartyg räknas av för att dämpa falska utslag i glesa celler. GPSJAM publicerar **inte** sitt exakta NIC/NACp-gränsvärde i FAQ (bakgrundsbilden nämner NACp). Uppdatering efter midnatt UTC.

**Flightradar24** (https://www.flightradar24.com/blog/inside-flightradar24/gps-jamming-map/): använder **NIC**, fönster på 6 eller 24 timmar, och bara områden med tillräckligt många flygningar och mottagare. Exakt NIC-tröskel publiceras inte.

**Designval här (live, regionalt Östersjön/Sverige):**

- Standard **H3 resolution 5** (finare än GPSJAM:s globala dygnskarta). Konfigurerbart.
- Live-hink **15 minuter** (`bucket_seconds: 900`). Senare milstolpar kan lägga 6 h / 24 h-rullning.
- Samma formel och band som GPSJAM (2 % / 10 %), plus **minsta stickprov 5** unika ICAO (god+dålig) innan en cell färgläggs; annars `insufficient`.
- Ett luftfartyg som är dåligt någon gång i hinken räknas som dåligt i den hinken.

## Lagring

**SQLite** (standardbiblioteket, filen `data/stv.sqlite`) är standard för en enda Windows-PC: noll serverprocess, enkel backup, tillräckligt för regional pollning. Tabeller: `observations`, `hex_stats`, `ingest_runs`. WAL-läge. TimescaleDB+PostGIS eller ClickHouse kan bli aktuellt om Joel senare vill ha flerårig global historia; det motiveras inte för MVP.

## Ström vs batch

`serve` kör en bakgrundstråd som pollar och skriver till SQLite (närmast *mikro-batch* varje `poll_seconds`). `ingest-adsb --once` är ett enstaka batchsteg, lämpligt för Task Scheduler eller felsökning. Ingen separat meddelandekö i MVP.

## API och karta

Lokalt FastAPI:

- `GET /api/health`, `/api/config`, `/api/status`
- `GET /api/hexes`, `/api/aircraft`, `/api/alerts`, `/api/rings`
- `POST /api/ingest` — en snapshot nu
- `GET /` — MapLibre-dashboard, OpenFreeMap-kakel

## Senare krokar (inte i första körbara milstolpen)

- AIS (Digitraffic REST/MQTT, Kystverket TCP, valfri aisstream.io-nyckel) och anomalier i fartygsspår.
- Lokalisering: radiohorisont (Schäfer m.fl. 2023) och ickelinjär minsta-kvadrat (Liu m.fl. 2025), plus tyngdpunkt som baslinje.
- NOTAM-korrelation (filimport; FAA NMS är inte självbetjäning).
- Historik, tysta perioder, EW-signatur, export GeoJSON/KML, konfidenspoäng.
- Mjukvaruinferens om störning vs spoofing och ev. konstellationsskillnader — **utan RF-data**, med lågt konfidens för band (L1/L2/L5 etc.).

## Öppna frågor till Joel

1. Ska airplanes.live-åtkomst sökas via mejl så att den källan kan användas regelbundet, eller räcker adsb.lol + ev. egen feeder?
2. Är H3-resolution 5 och 15-minutershink rätt för sydvästra Sverige, eller vill du ha GPSJAM-lik resolution 4 / 24 h som standardvy?
3. Hemposition är satt till Fotskäl 57,70°N 12,40°E — bekräfta koordinaten om den ska vara mer exakt.

## Källor (urval)

- GPSJAM FAQ: https://gpsjam.org/faq
- Flightradar24 GPS jamming map: https://www.flightradar24.com/blog/inside-flightradar24/gps-jamming-map/
- readsb JSON: https://github.com/wiedehopf/readsb/blob/dev/README-json.md
- airplanes.live API-arkiv: https://github.com/airplanes-live/api-archive
- 14 CFR 91.227: https://www.ecfr.gov/current/title-14/chapter-I/subchapter-F/part-91/subpart-C/section-91.227
- Liu, Lo, Blanch, Chen, Walter (2025), *Locating GNSS Interference Sources using ADS-B with Non-linear Least Squares*, NAVIGATION 72(3): https://doi.org/10.33012/navi.716
- Schäfer, Sõeruer, Kippak, Sadrak (2023), *Jammer on the Horizon*, ION GNSS+ 2023: https://disco.cs.rptu.de/downloads/publicationfiles/jammer_on_the_horizon.pdf
- auonsson, 30 mars 2024: https://threadreaderapp.com/thread/1774173721185382667.html

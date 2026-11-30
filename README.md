# ARA-klon

Lokal, öppen plattform för att upptäcka GNSS-störning utifrån **gratis** ADS-B-data (och senare AIS). Inspirerad av auonssons öppna arbete kring Allmänhetens radio anstalt, men det här är en oberoende klon — inte ett officiellt system och inte knutet till Försvarsmakten.

Allt är avsett att köras på **en vanlig Windows-PC** (t.ex. i Fotskäl), med SQLite på disk och en dashboard på [http://127.0.0.1:8000](http://127.0.0.1:8000). Ingen molntjänst, ingen Raspberry Pi, ingen radiohårdvara och inga betal-API:er krävs.

The English description follows the Swedish sections below.

## Krav

- Windows 10/11 (eller Linux/macOS). Python **3.11+** från [python.org](https://www.python.org/downloads/) — kryssa i *Add python.exe to PATH* vid installationen.
- Nätverk utåt för att hämta ADS-B: `adsb.fi` open data som primärkälla (1 req/s, ingen nyckel), med reserv `adsb.lol` (håll under ~500 anrop/dygn) och `airplanes.live`. Valfri anonym OpenSky som komplement. Flightradar24 används inte.
- Valfritt: en lokal `readsb`/`tar1090`-feeder om du redan har en.

**Ingen SDR, HackRF, RTL-dongle eller IQ-fil används.** Multi-GNSS-band analyseras i senare milstolpar enbart som mjukvaruinferens från ADS-B/AIS-mönster, med tydliga konfidensgränser.

## Starta på Windows

```powershell
git clone https://github.com/JejDee1/ara-clone.git
cd ara-clone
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
.\.venv\Scripts\python.exe -m ara_clone ingest-adsb --once
.\.venv\Scripts\python.exe -m ara_clone serve
```

## Sökvägar (lokalt)

| Vad | Standard (relativt projektroten) |
| --- | --- |
| Konfiguration | `config.yaml` (kopiera från `config.example.yaml`) eller miljövariabeln `ARA_CLONE_CONFIG` |
| Datakatalog | `data/` eller `ARA_CLONE_DATA_DIR` |
| SQLite | `data/ara.sqlite` |
| PID-fil | `data/ara-clone.pid` |
| Hemposition / avståndsringar | `home` i config, standard Fotskäl 57.70°N 12.40°E |

Docker (`Dockerfile`, `docker-compose.yml`) finns som **valfritt** alternativ, inte som rekommenderad körning.

## Dashboard (kort)

Mörk C2-/radar-yta, tangentbordsstyrd. `1`–`5` zoomar 5/20/50/100/200 km runt hempositionen. Pilar och `W`/`S`/`D` panorera, `H` hem, `Tab` bladlar larm, `Enter` detalj, `Esc` tillbaka, `?` hjälp. Statusraden visar feedhälsa, senaste uppdatering och larmantal. Larmnivåer: **P1** (röd hex), **P2** (gul hex), **P3** (enskilt luftfartyg) — utan blink.

Se [docs/style.md](docs/style.md), [docs/forsvarsmakten-ui.md](docs/forsvarsmakten-ui.md) och [docs/architecture.md](docs/architecture.md).

## Design och källor

- [docs/adsb-architecture.md](docs/adsb-architecture.md) — ADS-B-pipeline, NIC/NACp, H3, lagring
- [docs/architecture.md](docs/architecture.md) — runtime-val (ingen MuCore), Windows-drift, modulgränser

Flaggning: NIC &lt; 7 eller NACp &lt; 8 räknas som degraderat när fältet finns. MLAT- och TIS-B-positioner exkluderas. Luftfartyg som aldrig rapporterar NIC räknas inte som vare sig bra eller dåliga. Hex-aggregering följer GPSJAM-formeln `100 * max(0, n_bad - 1) / (n_good + n_bad)`.

## CI (GitHub Actions)

En fri CI-workflow ligger som mall i [docs/github-actions-ci.yml](docs/github-actions-ci.yml). Den kunde inte checkas in under `.github/workflows/` med den OAuth-token som användes vid första pushen (saknar `workflow`-scope). Kopiera filen till `.github/workflows/ci.yml` i GitHub-gränssnittet, eller pusha den efter att repot har `workflow`-behörighet.

## Tester

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
```

---

# ARA-clone (English)

A local, open GNSS-interference monitor built from **free** ADS-B data (AIS later). Inspired by auonsson’s public ARA work; this is an independent clone, not an official system and not affiliated with the Swedish Armed Forces.

Designed to run on a **standard Windows PC** (e.g. in Fotskäl, Sweden): local SQLite, dashboard at http://127.0.0.1:8000. No cloud, no Pi, no radio hardware, no paid APIs.

Install Python 3.11+ from python.org (add to PATH), then `.\scripts\start.ps1`. Stop with `Ctrl+C` or `.\scripts\stop.ps1`. Optional logon start: `.\scripts\register-task.ps1`. Docker is optional only.

Default home position for range rings is Fotskäl (57.70 N, 12.40 E), configurable in `config.yaml`. Data lives in `data/ara.sqlite`.

**No SDR / HackRF / RTL-SDR / IQ input.** The stack is Python, FastAPI, SQLite, MapLibre and free map tiles (OpenFreeMap). Interfaces between ingest, inference, storage, API and UI are kept modular.

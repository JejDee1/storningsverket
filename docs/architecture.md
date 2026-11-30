# Arkitektur och runtime-val

Det här dokumentet beskriver *hur* Störningsverket (Pejl m/26, kort STV) är tänkt att köras, varför stacken ser ut som den gör, och sökningen efter “MuCore”. Den tekniska ADS-B-pipelinen finns i [adsb-architecture.md](adsb-architecture.md).

## Beslut i korthet

- **Runtime:** fri Python 3.11+ (FastAPI, httpx, h3, uvicorn, SQLite). Ingen MuCore-beroende.
- **Värd:** Joels egen Windows-PC i Fotskäl. Ingen systemd, ingen nödvändig moln- eller Pi-drift. Docker är valfritt.
- **Lagring:** lokal SQLite under `data/stv.sqlite`.
- **UI:** dashboard på `http://127.0.0.1:8000`.
- **Hårdvara:** ingen radio/SDR. Bara CPU + nätverk (plus ev. en redan befintlig lokal readsb-HTTP/fil).
- **Modularitet:** tydliga gränssnitt mellan ingest, inferens, lagring, API och UI så att ett annat runtime senare kan ersätta Python utan att blanda lagren.

## Sökning efter MuCore (2026-11-30, tidsboxad)

Joel nämnde “MuCore” som tänkt runtime men visste inte vilket projekt det avsåg. En sökning gjordes mot PyPI, npm, crates.io, GitHub och öppna dokumentationssidor. Inget paket som är ett fritt, lämpligt *beräknings-/applikationsruntime* för den här pipelinen på en Windows-PC identifierades.

| Källa | Resultat | URL |
| --- | --- | --- |
| PyPI `mucore`, `mu-core`, `MuCore`, `mu_core`, `mucore-runtime` | HTTP 404, inget paket | https://pypi.org/pypi/mucore/json (och motsvarande namn) |
| npm-sökning `mucore` | Endast `@ayu-mu/core-common` (affärskomponenter, irrelevant) | https://www.npmjs.com/package/@ayu-mu/core-common |
| crates.io `mucore` | 0 crates | https://crates.io/api/v1/crates?q=mucore |
| sven-n/MuMain “MUCore” | Verktygsmodul i en MU Online-spelklient (C++ typ/math/logg), inte ett app-runtime | https://github.com/sven-n/MuMain/issues/59 |
| GuidoPollini/MuTools “MuCore” | Maya-wrapper för riggmakron (2016), inte ett generellt runtime | https://github.com/GuidoPollini/MuTools |
| abap34/mu `MuCore` | Intern kompilator-/interpretatormodul i ett experimentellt Julia-språk | https://github.com/abap34/mu |
| neuralnorthwest/mu | Go-mikrotjänst-ramverk (“Mu”, inte MuCore) | https://github.com/neuralnorthwest/mu |
| sahuagin/mu | Kodagent-runtime (mapp `mu-core/`), pre-MVP, inte på crates.io; för agentloggar, inte GNSS/C2 | https://github.com/sahuagin/mu |
| micro/mu | Personlig assistent-runtime i Go (“Mu”), inte ett inbäddningsbart Python-compute-lager | https://github.com/micro/mu |

**Slutsats:** Inget av ovanstående är ett fritt, stabilt, Python-vänligt runtime för lokal ADS-B-ingest och en kart-dashboard. Projektet använder därför den fria Python-stacken. Arkitekturen hålls medvetet modulär ifall Joel senare pekar ut ett annat ramverk.

## Moduler (portningsgränser)

```
[ADS-B/AIS-källor] -> ingest (normalisering, flaggning)
        -> lagring (SQLite-repository)
        -> inferens (aggregering, senare lokalisering, larm)
        -> API (JSON, oförändrat kontrakt så långt det går)
        -> UI (statisk MapLibre-klient mot /api/*)
```

- `storningsverket.config` — inställningar, inga hårdkodade Unix-sökvägar (`pathlib`, miljövariabler).
- `storningsverket.adsb` — hämtning, normalisering, NIC/NACp-flaggning, H3-aggregering.
- `storningsverket.db` — enda stället som talar SQL.
- `storningsverket.api` — HTTP. Kan bytas mot en annan server så länge JSON-kontraktet behålls.
- `storningsverket.static` — UI, ingen affärslogik utöver presentation.
- Senare paket (`ais`, `localize`, `notam`, …) kopplas in bakom samma API/lagring.

## Windows-drift

Stödd modell är **en process**: `python -m storningsverket serve` startar FastAPI/uvicorn och en bakgrundstråd som pollar ADS-B. Ingen systemd-unit. Processhantering:

1. Förgrund: `scripts/start.ps1` (Ctrl+C för att stanna).
2. PID-fil `data/stv.pid` + `python -m storningsverket stop` / `scripts/stop.ps1`.
3. Valfritt: `scripts/register-task.ps1` registrerar en aktivitet *At logon* i Aktivitetsschemaläggaren.

Kod är plattformsoberoende (`pathlib`, standardbibliotekets `sqlite3` och `threading`, inga Unix-only-beroenden). Samma kommandon fungerar på Linux via `scripts/start.sh`.

Dashboarden binds standard till `127.0.0.1:8000` (bara den egna datorn). Ändra `host`/`port` i `config.yaml` om Joel vill nå den från ett annat kort i samma LAN — det är ett medvetet val, inte standard.

## Kostnad

Endast fria källor och bibliotek. ADS-B-rotation: lokal `readsb` först om den är konfigurerad, därefter `opendata.adsb.fi` (v3, 1 req/s, ingen nyckel), sedan `adsb.lol` (rapporterad dygnskvot ~500, klienten cappar vid 450) och `airplanes.live` (1 req/s; kan 403 från vissa IP tills projektet registreras hos contact@airplanes.live). Valfri anonym OpenSky som positions-komplement (saknar NIC/NACp). Flightradar24 används inte. Default `poll_seconds: 60`.

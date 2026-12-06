<p align="center"><img src="docs/brand/lockup-horizontal-dark.png" alt="Störningsverket" width="560"></p>

# Störningsverket – Pejl m/26

Kortnamn: **STV**.

Störningsverket – Pejl m/26 är ett lednings- och pejlsystem för att upptäcka, lägesbestämma och dokumentera störning och vilseledning av GNSS över Sverige och närområdet, från Nordkalotten till Kaliningrad och hela Östersjön. Systemet väger samman egna sensorer för ADS-B, AIS och GNSS med öppna källor som flygtrafik, sjötrafik, referensstationer, rymdväder, NOTAM och NAVTEX till en samlad lägesbild i realtid. Störningar larmas direkt. Störkällan pejlas in genom att mätningar korsas till sannolika sändarområden, och varje händelse rapporteras och arkiveras. Systemet körs lokalt, är byggt på öppen källkod och manövreras från tangentbordet i ett mörkt C2-gränssnitt.

Egna sensorer är valfria: utan dem bygger lägesbilden helt på de öppna källorna. Varje funktion finns både som tangent och som knapp. Inte ett officiellt system och inte knutet till Försvarsmakten.

Allt är avsett att köras på **en vanlig Windows-PC** (t.ex. i Fotskäl), med SQLite på disk och en dashboard på [http://127.0.0.1:8000](http://127.0.0.1:8000). Ingen molntjänst, ingen Raspberry Pi, ingen radiohårdvara och inga betal-API:er krävs.

## Ladda ner

Du behöver **inte** installera Python eller Inno Setup. Hämta den färdiga Windows-versionen från [senaste utgåvan](https://github.com/JejDee1/storningsverket/releases/latest):

1. Ladda ner **StorningsverketPejl-Setup-0.6.0.exe**.
2. Dubbelklicka på filen. Om Windows SmartScreen varnar: välj *Mer information* och sedan *Kör ändå*.
3. Installera (ingen administratör behövs). Starta **Störningsverket – Pejl m/26** från Start-menyn.
4. Instrumentpanelen öppnas på [http://127.0.0.1:8000](http://127.0.0.1:8000).
5. Konfiguration, databas och loggar ligger i `%LOCALAPPDATA%\Storningsverket`.

Som alternativ finns den portabla zip-filen **StorningsverketPejl-portable-0.6.0.zip**. Packa upp hela mappen och dubbelklicka på `StorningsverketPejl.exe` — exe-filen fungerar inte ensam utan katalogen `_internal`.

Utvecklare som vill bygga från källkod: se [docs/windows-installer.md](docs/windows-installer.md).

The English description follows the Swedish sections below.

## Uppgradera från 0.5.0, 0.4.0 eller 0.3.2

Kör den nya installationsfilen ovanpå den gamla – avinstallera inte först. Inställningar, nycklar, sensorer, pejlplats och databas i `%LOCALAPPDATA%\Storningsverket` behålls; databasen uppgraderas på plats (ny tabell för störkällor) och all historik finns kvar. Det gamla blocket `receivers:` flyttas automatiskt till listan `sensors:` och en kopia av den gamla filen sparas som `config.yaml.fore-0.4.0.bak`. Startguiden visas inte automatiskt efter en uppgradering (den finns under `Shift+G`).

## Skärmbilder (v0.4.0)

| | |
|---|---|
| ![Hela området: GNSS-referensstationer som kartlager](docs/screenshots/omrade-referensstationer.png) | ![X4: referensstationer per land](docs/screenshots/omrade-x4-tabell.png) |
| Hela Norden och Östersjön: 64 GNSS-referensstationer (`Shift+S`) | Referensstationer grupperade per land, sorterbara |
| ![OSINT: NOTAM och sjövarningar](docs/screenshots/omrade-osint-notam-navtex.png) | ![LÄGESSTATISTIK](docs/screenshots/lagesstatistik-tidsaxel.png) |
| OSINT som tips: NOTAM för alla FIR runt Östersjön och sjövarningar | LÄGESSTATISTIK per område med tidsaxel (`T`) |
| ![ATC-sektor med LYSSNA](docs/screenshots/atc-lyssna.png) | ![Flygplatser med radio](docs/screenshots/flygplatser-radio.png) |
| ATC-sektorer (`Z`) med frekvenser | FLYGPLATSER (alltid på, `Shift+F` döljer) |
| ![Inbyggd flygradio](docs/screenshots/flygradio-spelare.png) | ![SENSORER med egen GNSS](docs/screenshots/sensorer-gnss-sim.png) |
| Inbyggd flygradio (på som standard; bilden med simulerad ström) | SENSORER (`N`) med egen GNSS-mottagare |
| ![REGLAGE och KÄLLOR](docs/screenshots/reglage-kallor.png) | ![HJÄLP](docs/screenshots/hjalp.png) |
| REGLAGE (`B`) med KÄLLOR | HJÄLP (`?`) |
| ![DYGNSRAPPORT](docs/screenshots/dygnsrapport.png) | ![Topplisten](docs/screenshots/topplist-symmetri.png) |
| DYGNSRAPPORT (`Shift+D`) per område, bläddra mellan dygn | Topplisten med KARTLÄGE och DYGNSRAPPORT |
| ![Bottenlisten](docs/screenshots/bottenlist.png) | |
| Bottenlisten: etikett över värde | |

Mer om allt nytt: [docs/v040.md](docs/v040.md).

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

**Vyväxling:** en segmenterad kontroll under rubriken **KARTLÄGE** i topplisten (C2 / RUTNÄT / DELAD) och tangenten `V` stegar mellan lägena. C2 är den militärinspirerade radarytan (ringar, H3-hex, NIC-flaggade luftfartyg). RUTNÄT är den alternativa Leaflet-vyn (rutnätsvy med GPSJAM-liknande andel störda flygplan: rektangulärt rutnät, flygplanssilhuetter, tidsfönster). DELAD visar båda sida vid sida med synkad mitt och zoom. `F` växlar AIS-fartygslagret i C2-vyn.

**REGLAGE (knappanel, v0.2.1):** ett eget flytande fönster med stora knappar för allt som annars görs med tangentbordet, så att mus eller pekskärm räcker:

- **VISNING** — C2, RUTNÄT, DELAD, VÄXLA VY (`V`), NAMNETIKETTER (`Shift+N`), MÅLRUTA AV/PÅ (`Shift+Esc`), KARTMENY (`M`)
- **ZOOM OCH PANORERING** — 5/20/50/100/200/500 KM (`1`–`6`), REGION (`7`), ZOOMA IN (`+`), ZOOMA UT (`-`), PEJLPLATS (`H`), UPP/VÄNSTER/HÖGER/NER (pilar, `W`/`A`/`S`/`D`), RINGCENTRUM (`C`), ANGE PEJLPLATS (`Shift+H`), PEJLPLATS: FOTSKÄL (STANDARD)
- **KARTLAGER** — LUFTFARTYG (`Q`), FARTYG (AIS) (`F`), SPÅR (`Shift+T`), H3-HEX (`X`), RINGAR (`R`), SVEP / RUTNÄT (`G`), LARMMARKÖRER (`L`), ATC-SEKTORER (`Z`), FLYGPLATSER (`Shift+F`), REFERENSSTATIONER (`Shift+S`)
- **FILTER FLYG** — VISA: ALLA / MILITÄRA / STATLIGA / CIVILA (`J`)
- **FILTER FARTYG** — stega fartygstyp (`Shift+J`), ALLA TYPER och en knapp per typ
- **STÖRNING OCH PEJL** — SANNOLIKHET (`K`), UTJÄMNAD KARTA (`Shift+U`), RÄKNA OM (`Shift+K`), SPOOFING (`P`), SKÄRNINGAR (`Ä`), STÖRPLATSER (OSINT) (`Shift+P`), REDIGERA STÖRPLATSER (`Shift+O`), LOKALISERING (`Shift+L`)
- **LARM OCH MÅL** — FÖREGÅENDE (`Shift+Tab`), NÄSTA (`Tab`), DETALJ (`Enter`), STÄNG (`Esc`)
- **UPPSPELNING** — HISTORIK (`Y`), SPELA/PAUSA (mellanslag), HAST 1×/10×/60× (`M`), FÖRSTA (`Home`), -10 STEG (`[`), -1 STEG (`,`), +1 STEG (`.`), +10 STEG (`]`), SISTA (`End`)
- **RAPPORTER OCH DATA** — DYGNSRAPPORT (`Shift+D`), RAPPORTARKIV (`Shift+R`), HÄNDELSER (`Shift+C`), LÄGESSTATISTIK (`T`), OSINT (`Å`), HÄMTA NU (`I`), GEOJSON (`E`), KML (`Shift+E`)
- **FLYGRADIO** — FLYGRADIO (`Shift+M`), RADIODOCKA (`Shift+A`)
- **SYSTEM** — INSTÄLLNINGAR (`O`), STARTGUIDE (`Shift+G`), DEBUG (`U`), LJUD (`Ö`), HJÄLP (`?`)
- **KÄLLOR** — pausa eller starta varje dataflöde: ADS-B NÄT, AIS DIGITRAFFIC, AIS KYSTVERKET, AIS AISSTREAM, AIS AISHUB, AIS BARENTSWATCH, EGNA SENSORER, OSINT, GNSS-REFERENS, NOTAM

Knapparna och tangenterna anropar samma funktioner, så av/på-lägen (lager, vy, zoomförval, uppspelning, trend, hjälp) visas alltid lika oavsett väg. Uppspelningsknapparna är gråa tills HISTORIK är på. Dra i rubriken för att flytta panelen; den håller sig inom fönstret och kommer ihåg både läge och om den var öppen (webbläsarens `localStorage`).

### Nytt i v0.6.0

- **REGLAGE i nya grupper** med tydliga rubriker i fast ordning: VISNING, ZOOM OCH PANORERING, KARTLAGER, FILTER FLYG, FILTER FARTYG, STÖRNING OCH PEJL, LARM OCH MÅL, UPPSPELNING, RAPPORTER OCH DATA, FLYGRADIO, SYSTEM och KÄLLOR. Varje knapp visar sin tangent. SENSORER har flyttats ut ur REGLAGE och nås med knappen SENSORER i topplisten eller tangenten `N`.
- **UTJÄMNAD KARTA** (`Shift+U`, knapp under STÖRNING OCH PEJL, på som standard, sparas i `prefs.json`). PÅ väljer störsändarens räckvidd steglöst per ruta i stället för i fasta steg, dämpar avvikande gränspassager mjukt i stället för med ett hårt tak och jämnar ut sannolikhetsytan lätt innan 50/90 %-områdena tas fram, så att bandmönstret försvinner. Vilka källor som visas och deras kvalitet avgörs alltid av samma beräkning som i v0.5.0, och punkten får bara flytta sig inom källans 50 %-område (annars behålls v0.5.0-resultatet för den källan). AV ger exakt v0.5.0-utseendet. På inspelad data flyttade sig punkterna 0–29 km.
- **Åldersblekning på kartan:** ett mål som inte fått ny position på 60 s bleknar gradvis (symbol och namnetikett) ned till 20 % precis innan det tas bort — flygplan efter 120 s, fartyg efter 10 min (förtöjda/ankrade 20 min).
- **Dygnsrapporten: militär uppehållsflygning över 30 min.** Ny del i rapportfönstret, TXT och PDF som listar varje militärt luftfartyg som uppehåller sig i samma område i mer än 30 minuter med lufttankning, signalspaning/telekrig, luftburen radarspaning, havsövervakning/ubåtsjakt eller liknande spaning (t.ex. KC-135, KC-46, A330 MRTT, RC-135, GlobalEye, RQ-4, MQ-9, P-8, P-3, Atlantique). Även typer utan känd roll tas med om de är militära och flyger racetrack, orbit eller lågt sökmönster över hav. För varje: anrop/hex/typ, område (centrum, havsområde och närmaste ort), start, slut, varaktighet och aktiviteten tydligt märkt **bedömning** med grund (typ och mönster). Stridsflyg, skolflyg och låg flygning vid flygplatser tas inte med.

### Nytt i v0.5.0 (etapp 1)

- **Automatisk pejling av störkällor.** Var 5:e minut, utan knapptryck, räknas störkällorna fram ur de senaste 45 minuternas ADS-B-data. Metoden letar upp de punkter där flygplan går från ren (NIC ≥ 7) till störd (NIC < 7, NIC 0 räknas med) eller tillbaka. Sådana punkter ligger på störsändarens radiohorisont, som växer med flyghöjden. MLAT/TIS-B och flygplan under 3 000 ft tas bort. Störda flygplan grupperas så att varje källa får en egen uppskattning med 50 %- och 90 %-yta (ingen sammanvägd klump mellan två källor). En källa vars centrum flyttar sig stadigt (3–35 knop) markeras som *rörlig – trolig fartygsburen*. Ingen RSSI/NLS-anpassning görs, eftersom den kräver egna mottagare. **RÄKNA OM** (`Shift+K`) tvingar en beräkning direkt.
- **Kvalitet per källa:** GOD (minst 4 gränspassager och liten yta) eller OSÄKER visas med punkt och etikett. SÖKOMRÅDE visas bara som en yta. Statusfältet **STÖRKÄLLOR** visar antal och orsak, t.ex. *för få störda flygplan (n=2)*.
- **Levande hexlager:** rullande 60 minuter med grövre celler (H3 res 4 i regionvy, 5–6 inzoomat) och lägre golv (3 flygplan, 2 inzoomat), så att störda områden faktiskt lyser.
- **Gamla mål försvinner:** flygplan utan ny position bleknar efter 60 s och tas bort efter 120 s. Fartyg tas bort efter 10 min under gång och efter 20 min till ankars eller förtöjda (räknat på källans egen positionstid). Mål från källor som är pausade i REGLAGE döljs.
- **Flödeshälsa:** statusfältet **FLÖDEN n/m** visar per källa om den levererar (OK), är tyst i 5 min (TYST), ansluter eller har fel. aisstream-anslutningen återansluts av sig själv efter 3 min utan data, och en insamlare vars tråd har dött startas om.
- `stv --config <fil> serve` använder nu databasen och datakatalogen i den angivna filen.
- **ATC-sektorerna** ritas 50 % mer genomskinligt (yta och kant).
- **Fartygstyper:** REGLAGE → FARTYGSTYPER har en knapp per typ: LAST, TANK, PASSAGERARE, FISKE, BOGSER/ARBETE, SNABBGÅENDE, SEGEL/FRITID, MYNDIGHET/SAR/LOTS, **MILITÄRA**, ÖVRIGA och OKÄND TYP. `Shift+J` bläddrar mellan alla typer och en typ i taget. Militära fartyg är en egen typ med egen färg (rosa). De känns igen på AIS-typ 35 eller på marinens namnprefix (HMS, KNM, HDMS, FGS, ORP …); många örlogsfartyg sänder ingen AIS alls. Filtret för civila/militära/statliga luftfartyg finns kvar under `J`.
- **Namnetiketter** (`Shift+N`, knapp NAMNETIKETTER under LAGER) visar anropssignal eller registrering på luftfartyg (från zoom 5) och namn på fartyg (från zoom 6,5), i fartygets färg.
- **Egna sensorer** läses hela tiden. En TCP-, WebSocket- eller GNSS-länk som tystnar i 90 s kopplas ned och återansluts, med nytt försök minst var 30:e sekund.
- **Störplatser (OSINT):** en lista över kända och misstänkta störplatser med källhänvisning och säkerhet (hög/medel/låg). Den visas som kartlager (`Shift+P`, lila streckade områden) och redigeras under REGLAGE → REDIGERA STÖRPLATSER (`Shift+O`). Listan sparas i `jammer_sites.json` i datakatalogen. Från start finns Okunevo och Baltijsk (Kaliningrad), området väster och sydväst om S:t Petersburg samt Petjenga och Olenja (Kolahalvön), var och en med källor (Defense News, GPS Solutions 2026, ERR, Traficom, The Barents Observer, Nkom). Listan är tips och inga fakta. I den automatiska pejlingen fungerar den som en svag förhandsvikt: sannolikheten nära en aktiv plats förstärks bara där data redan pekar dit. Data kör alltid över listan, kvalitetsgraden höjs aldrig och historiska platser används inte. En uppskattning nära en plats får texten *nära OSINT-plats …*.
- **Kandidatfartyg:** för en rörlig störkälla listar STV de AIS-fartyg som ligger inom källans 90 %-yta och har ungefär samma fart och kurs. Klicka på störkällans punkt för att se listan. Det är kandidater, aldrig ett konstaterande: AIS kan vara avstängt eller falskt, och en störsändare kan finnas ombord på ett fartyg utan AIS.

### Nytt i v0.4.0

Hela listan med förklaringar finns i [docs/v040.md](docs/v040.md). I korthet:

- **Egna sensorer på en egen sida.** Knappen **SENSORER** (`N`) i topplisten. Så många sensorer du vill: ADS-B (BEAST/SBS/JSON), AIS (NMEA TCP/UDP, valfri JSON över HTTP eller WebSocket) och **GNSS u-blox** (NMEA + UBX över serieport/USB eller TCP). GNSS-sensorn larmar när fixen tappas, när C/N0 faller och när mottagarens störindikator (jamInd) slår till.
- **AIS efter 31 december 2026.** aisstream.io stängs; STV varnar och visar AISHub (gratis för den som delar data) och hur man bygger en egen AIS-station.
- **AIS-spoofing (F1)** som eget larm: orimliga hopp, position på land, slingor och kluster. Hamnar, ankringar, förtöjda fartyg, basstationer/AtoN och skärgårdstrafik ger inga larm; ett larm per kluster, P2.
- **Lokalisering:** F3-ellips (50 %/90 %) med MGRS, X1 parvisa horisontskärningar som kartlager (`Ä`), X9 egen GNSS-sensor som villkor, X8 varning när underlaget är tunt, och **X4 GNSS-referensstationer** (alla 64 EUREF/IGS-realtidsstationer i Norden och Östersjön via BKG, fri) med SNR per band, LOESS och Z-score, grupperade per land och som kartlager (`Shift+S`).
- **Fartyg på västkusten och fartygssymboler:** Bohuslän, Kattegatt, Skagerrak och Danmark kommer från aisstream.io och kräver en gratis nyckel. Installationsfilen innehåller aldrig någon nyckel, så i en installerad app syns bara Östersjön (Digitraffic) tills nyckeln sparats under INSTÄLLNINGAR (`O`) – den hamnar i `%LOCALAPPDATA%\Storningsverket\keys.json` och följer med vid uppgradering. Saknas nyckeln, eller avvisas/når inte anslutningen, visas en tydlig rad överst på kartan (nyckeln visas aldrig, inte heller i felmeddelanden). Fartyg ritas som skrov som pekar i stävriktningen (annars kurs över grund), runda när de ligger still eller saknar kurs, färgade efter fartygstyp (last, tank, passagerare, fiske, bogser/arbete, snabbgående, segel/fritid, myndighet/SAR/lots, övrigt, okänd), med ett kort 6-minuters kursstreck från zoom ca 8. Namn och typ hålls kvar mellan uppdateringar och omstarter.
- **Flygplatser och flygradio:** FLYGPLATSER i grundkartan, alltid på och oberoende av ATC: alla svenska linjeflygplatser och stora militära, de största i Norden, Baltikum och Polen samt Kaliningrad (122 st, OurAirports). LYSSNA spelar strömmen i STV:s fönster FLYGRADIO · MOTTAGARE (*Inbyggd flygradio*, på som standard, i REGLAGE och INSTÄLLNINGAR, `Shift+M`); flygplatser utan ström visar frekvenser och en grå LYSSNA. Flera stationer samtidigt (högst 6), ett fönster per station med egen volym och TYST; – minimerar till en docka ovanför statusraden (`Shift+A`: alla). Ljud inom ~5 s via en lokal genomkoppling på 127.0.0.1 (byten vidare direkt, inget spelas in, cachas eller sparas). Fungerar i Firefox, Edge och Chrome: i Chrome/Edge spelas ljudet via Media Source; Firefox saknar Media Source för MP3, så där (och som reserv om Media Source inte ger ljud inom 4 s) avkodas MP3-ramarna i webbläsarens WebAudio i små bitar som spelas direkt och sedan släpps – inget sparas. DEBUG-raden visar vilken väg som används och senaste fel. Om strömmen inte går att spela: STRÖM EJ TILLGÄNGLIG med länk till webbläsaren, se [docs/v040.md](docs/v040.md).
- **KONTROLL (kontrollkanaler):** Flygradio Lives kontrollkanaler visas i radiolistan hos den flygplats som ansvarar för dem, under rubriken KONTROLL nedanför TWR/APP/ATIS (tooltip: täcker ett större område). Flygplatser med kontrollkanaler får en liten gul punkt på kartan och ett K i rutan. Fördelningen är en tabell i `src/storningsverket/radio/control.py` (`CONTROL_TABLE`, första matchande rad vinner) och är lätt att ändra:

  | Kanal på Flygradio Live | Frekvens | Flygplats | Grund |
  |---|---|---|---|
  | Göteborg Control | 124,675 | ESGG Landvetter | namnet Göteborg |
  | Stockholm Control | 123,750 | ESSA Arlanda | namnet Stockholm (märkt ESSA) |
  | Sweden Control | 128,625 | ESMS Malmö | Malmö ACC, alla sektorer under FL245 |
  | Sweden Control ACC | 124,405 | ESMS Malmö | Malmö ACC, över FL245 |
  | Sweden Control S9 | 135,985 | ESMS Malmö | Malmö ACC sektor 9 |
  | Såtenäs F7 CTL | 134,550 | ESIB Såtenäs | märkt ESIB |
  | övriga Sweden Control-sektorer | – | norr/öster → ESSA (Stockholm ACC), söder/väster → ESMS (Malmö ACC); okänd sektor → ESMS (mottagarna står i Västsverige) | |
  | övriga kontroll-/inflygningskanaler | – | flygplatsen i kanalnamnet, annars närmast mottagaren | |

  Frekvenskällor för Sweden Control: VATSIM Scandinavia LoP och FrequentieNet (inte AIP; inte för navigering).
- **Flygplansfoton:** litet foto från Planespotters.net i luftfartygets målruta (bara vid klick, med fotograf och länk; kan stängas av i INSTÄLLNINGAR).
- **Lugnare H3-hex:** inga kantlinjer för friska celler, finare celler när du zoomar in.
- **Hela området:** NOTAM för ESAA, ENOR, EFIN, EKDK, EETT, EVRR, EYVL, EPWW och UMKK, sjövarningar för hela Östersjön och nyheter från Norden och Baltikum som OSINT-tips; LÄGESSTATISTIK och dagsrapporten per område (Finska viken, Baltikum, Gotland m.fl.).
- **Dagsrapport 21:00 UTC** som popup och via knappen **DYGNSRAPPORT** (`Shift+D`) i topplisten: eget flyttbart fönster med nivå, tabell per område och sammanfattning; bläddra med ◀ FÖREGÅENDE / NÄSTA ▶ eller ← / →, välj dygn och område. RAPPORTARKIV (`Shift+R`), PDF och TXT. **HÄNDELSEARKIV** (`Shift+C`).
- **LÄGESSTATISTIK** (`T`): G1 NIC-andel, G2 störningsområden, G3 militärt flyg, G5 förra veckan, med tidsaxel.
- **OSINT** (`Å`): tips med källa — valfri X-sökning (egen token), LFV:s restriktionsområden, navigationsvarningar, rymdväder och nyhetsflöden — aldrig som fakta.
- **ATC** (`Z`): flygledningssektorer under flygplatssymbolerna; LYSSNA för de kanaler Flygradio Live sänder.
- **REGLAGE → KÄLLOR:** varje flöde kan pausas. **DEBUG** (`U`), **LJUD** (`Ö`), **STÄNG MÅLRUTOR** (`Shift+Esc`), ✕ på alla fönster, uppspelning 1×/10×/60× med klocka, källa per mål och "Ses av N källor".
- Större logotyp, KARTLÄGE-gruppering av C2/RUTNÄT/DELAD, allt gränssnitt på svenska.
- Uppgradering från 0.3.2 behåller inställningar, nycklar och sensorer; startguiden tvingas inte fram.

#### Flera egna sensorer (också nytt i v0.4.0)

- **Så många egna sensorer du vill.** INSTÄLLNINGAR → SENSORER visar först en rad; **LÄGG TILL SENSOR** (`Alt+N`) ger en till, och så vidare. Varje sensor har namn, typ (ADS-B BEAST/SBS/JSON, AIS NMEA TCP/UDP), adress, egen sensorplats eller pejlplatsen, TESTA ANSLUTNING och TA BORT. Alla körs samtidigt och målen märks med vilken sensor de kom från.
- **Högerklick → ANGE SENSORPLATS HÄR ▸** listar alla sensorer och NY SENSOR HÄR. Tangenten **`M`** öppnar samma kartmeny från tangentbordet.
- Statusraden **SENSORER** sammanfattar alla sensorer (håll muspekaren över för en rad per sensor, klicka för inställningarna). Alla sensorer syns på kartan i C2, RUTNÄT och DELAD.
- Gamla inställningar (`receivers:` från v0.3.1/v0.3.2) flyttas automatiskt till den nya listan `sensors:`, med säkerhetskopia.
- Ny simulator `scripts/sim_sensors.py` (BEAST, SBS, JSON, AIS NMEA TCP/UDP, felfall). Se [docs/sensorer.md](docs/sensorer.md).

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
| Sannolikhetskarta | En uppskattning per störkälla (automatiskt var 5:e minut) med sannolikhet per ruta och 50/90 %-yta; STÖRKÄLLOR i statusraden. | `K`, `Shift+K` | [docs/papers.md](docs/papers.md) |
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

## Datakällor, licenser och tack

| Källa | Används till | Villkor |
|---|---|---|
| [adsb.fi](https://adsb.fi/) open data | ADS-B, primärkälla | Fri, personligt/icke-kommersiellt bruk, 1 anrop/s |
| [airplanes.live](https://airplanes.live/), [adsb.lol](https://adsb.lol/) | ADS-B reserv och korsvalidering | Fri, med anropsgränser |
| [Fintraffic Digitraffic](https://www.digitraffic.fi/) | AIS Östersjön, Bottniska och Finska viken | CC BY 4.0 |
| [Kystverket](https://www.kystverket.no/), [BarentsWatch](https://www.barentswatch.no/) | AIS Norges kust | NLOD / egna villkor (BarentsWatch kräver eget konto) |
| [aisstream.io](https://aisstream.io/) | AIS västkusten (till 31 dec 2026) | Egen nyckel |
| [AISHub](https://www.aishub.net/) | AIS mot egen delad mottagare | Egen mottagare krävs |
| [BKG / EUREF / IGS](https://igs.bkg.bund.de/) | GNSS-referensstationer (RINEX, SNR) | Öppna data, källa anges |
| [FAA NOTAM Search](https://notams.aim.faa.gov/notamSearch/) | NOTAM för FIR runt Östersjön | Offentlig sökning, högst en gång per halvtimme |
| [Sjöfartsverket](https://navvarn.sjofartsverket.se/) | Navigationsvarningar/NAVTEX | Offentliga varningar |
| [NOAA SWPC](https://www.swpc.noaa.gov/) | Rymdväder (Kp) | Public domain |
| [LFV](https://www.lfv.se/) | Luftrum, ATC-sektorer och restriktionsområden | CC BY 4.0 |
| [Flygradio Live](https://flygradiolive.se/) | Stationslista (namn, frekvenser) och uppspelning av deras öppna strömmar | Ljudet hämtas från deras öppna ström via STV:s lokala genomkoppling (127.0.0.1, bara byten vidare live); STV spelar inte in, cachar eller sparar |
| [OurAirports](https://ourairports.com/) | Flygplatser (namn, positioner) och frekvenser för flygplatser utan ström | Public domain |
| [Planespotters.net](https://www.planespotters.net/) | Flygplansfoton i målrutan (foto-API) | Fotografen krediteras med länk; bilden visas direkt från Planespotters, svaret sparas högst 24 h |
| [OpenFreeMap](https://openfreemap.org/) / OpenStreetMap | Bakgrundskarta | ODbL (© OpenStreetMap-bidragsgivare) |
| Nyhetsflöden: Sveriges Radio Ekot, DN, Yle, DR, ERR, LSM, Notes from Poland | OSINT-tips med länk | Rubrik och länk till källan |

Programvara: FastAPI, SQLite, MapLibre GL JS, Leaflet, H3, PyInstaller och Inno Setup – alla fria/öppna.

## Kända begränsningar

- X4 behöver några timmars hämtningar innan avvikelser i SNR blir meningsfulla.
- Lokaliseringen ger ett sökområde, inte en exakt position. Modellen antar 30 m antennhöjd och en räckvidd mellan 60 och 600 km. Med få gränspassager blir det bara ett sökområde. Enstaka falska källor kan dyka upp, särskilt i utkanten av täckningen (t.ex. Nordtyskland) eller där två källors områden överlappar (södra Östersjön); de är märkta SÖKOMRÅDE eller OSÄKER.
- Landmodellen för AIS-spoofing är grov; alla AIS-spoofinglarm är tips.
- NOTAM och navigationsvarningar läses från offentliga webbsidor och kan behöva justeras om sidorna ändras.
- ATC-sektorer finns bara för Sverige (grannländerna saknar motsvarande fria data).
- Flygradio Lives strömmar sänds bara när deras mottagare är igång. Deras server skickar ett dubbelt CORS-huvud (`*, *`), som webbläsaren avvisar; därför går ljudet via STV:s **lokala genomkoppling**: en liten server som bara lyssnar på 127.0.0.1 (egen, slumpad port), hämtar `https://flygradiolive.se/live/<station>.mp3` och skickar byten vidare direkt med ett giltigt CORS-huvud samt Referer och User-Agent. Inget spelas in, cachas eller skrivs till disk; en uppkoppling per öppet mottagarfönster (högst 6), som stängs när fönstret stängs. Den tar bara emot Flygradio Lives stationsnamn och är ingen öppen proxy.
- aisstream.io stängs 31 december 2026.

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

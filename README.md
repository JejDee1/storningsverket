<p align="center"><img src="docs/brand/lockup-horizontal-dark.png" alt="Störningsverket" width="560"></p>

# Störningsverket – Pejl m/26

Kortnamn: **STV**. Aktuell utgåva: **v0.6.0**.

Störningsverket – Pejl m/26 är ett lokalt program för att upptäcka, lägesbestämma och dokumentera störning och vilseledning av GNSS (GPS m.fl.) över Sverige och närområdet – från Nordkalotten till Kaliningrad och hela Östersjön. Det läser civil ADS-B (främst flygplanens NIC och NACp) och AIS, flaggar degraderade positioner, aggregerar dem i ett H3-rutnät och pejlar störkällor ur radiohorisonten där flygplan går mellan ren och störd signal. Spoofing (falsk position) hanteras skilt från störning.

Programmet körs på en vanlig Windows-dator, lagrar allt i en lokal SQLite-databas och visar en mörk C2-karta på [http://127.0.0.1:8000](http://127.0.0.1:8000). Ingen molntjänst, ingen radiohårdvara och inga betal-API:er krävs. Egna ADS-B-, AIS- och GNSS-mottagare är valfria; utan dem bygger lägesbilden på öppna källor. Varje funktion finns både som tangent och som knapp. Källkoden är fri (MIT). Inte ett officiellt system och inte knutet till Försvarsmakten.

## Ladda ner och installera

Hämta den färdiga Windows-versionen från [senaste utgåvan](https://github.com/JejDee1/storningsverket/releases/latest). Du behöver inte installera Python.

1. Ladda ner **StorningsverketPejl-Setup-0.6.0.exe**.
2. Dubbelklicka på filen. Installationsfilen är osignerad, så Windows SmartScreen kan varna: välj *Mer information* och sedan *Kör ändå*.
3. Installera (ingen administratör behövs). Starta **Störningsverket – Pejl m/26** från Start-menyn.
4. Instrumentpanelen öppnas på [http://127.0.0.1:8000](http://127.0.0.1:8000).
5. Konfiguration, databas, nycklar och loggar ligger i `%LOCALAPPDATA%\Storningsverket`.

Som alternativ finns den portabla zip-filen **StorningsverketPejl-portable-0.6.0.zip**. Packa upp hela mappen och dubbelklicka på `StorningsverketPejl.exe` — exe-filen fungerar inte ensam utan katalogen `_internal`.

**Uppgradera** från 0.5.0, 0.4.0 eller 0.3.x genom att köra den nya installationsfilen ovanpå den gamla – avinstallera inte först. Inställningar, nycklar, sensorer, pejlplats och databas behålls; databasen uppgraderas på plats.

Utvecklare som vill bygga från källkod: se [docs/windows-installer.md](docs/windows-installer.md) och avsnittet [Körning från källkod](#körning-från-källkod) längst ner.

### Första start och AIS-nyckel

Vid första start öppnas en startguide (`Shift+G` öppnar den senare). Där och under **INSTÄLLNINGAR** (`O`) lägger du in valfria nycklar.

**aisstream.io** täcker västkusten, Kattegatt och Skagerrak (Digitraffic täcker Östersjön, Kystverket Norges kust). Nyckeln är gratis men tjänsten stängs den 31 december 2026; nya nycklar kan inte längre skapas, en befintlig fungerar till dess. Ersättning är egen AIS-mottagare under SENSORER och/eller AISHub.

Lägg in nyckeln så här – **klistra aldrig in en verklig nyckel i ärenden, chattar eller i det här repot**:

- Enklast: **INSTÄLLNINGAR** (`O`) → fältet för aisstream.io. Nyckeln sparas bara på den här datorn i `keys.json` (i datakatalogen), skyddad för din Windows-användare. Den visas inte igen och skrivs inte i loggar eller API-svar.
- Alternativt som användarmiljövariabel `AISSTREAM_API_KEY`, eller fältet `ais.aisstream_key` i din lokala `config.yaml`.

Utan nyckel är aisstream avstängt. En gul list på kartan påminner om att västkustens fartyg då saknas. BarentsWatch och AISHub har egna fält i samma dialog. Startguiden visas inte automatiskt efter en uppgradering.

Standardpejlplats för avståndsringar är Fotskäl (57,70° N, 12,40° E). Ändra med `Shift+H`, högerklick på kartan eller i inställningarna.

## Skärmbilder (v0.6.0)

| | |
|---|---|
| ![C2-kartan med störkällor, luftfartyg, fartyg och larm](docs/screenshots/karta-oversikt.png) | ![REGLAGE i logiska grupper](docs/screenshots/reglage.png) |
| C2-läget under en livesession 2026-12-05 (samma yta som i v0.6.0): luftfartyg, AIS-fartyg, larmlistan och automatiska störkällor med 50/90 %-ellipser. | REGLAGE (`B`): grupperad knappanel med samma funktioner som tangentbordet. SENSORER ligger i topplisten (`N`), inte i panelen. |
| ![Utjämnad sannolikhetskarta](docs/screenshots/sannolikhet-utjamnad.png) | ![Bandad sannolikhetskarta som i v0.5.0](docs/screenshots/sannolikhet-band.png) |
| UTJÄMNAD KARTA på (`Shift+U`). *Inspelad ADS-B från 2026-12-04, uppspelad i en lokal testserver.* Den gula listen är varningen att aisstream-nyckel saknas i den sessionen. | Samma data med utjämningen av: exakt v0.5.0-utseendet med tydligare band i sannolikhetsytan. |
| ![Närbild utjämnad karta](docs/screenshots/sannolikhet-utjamnad-narbild.png) | ![Närbild bandad karta](docs/screenshots/sannolikhet-band-narbild.png) |
| Samma källa i södra Östersjön, utjämnat. Punkten får bara flytta sig inom den bandade 50 %-radien. | Samma källa, bandat läge. |
| ![Dygnsrapport med uppehållsflygning](docs/screenshots/dygnsrapport-uppehall.png) | ![Åldersblekning](docs/screenshots/alderblekning.png) |
| DYGNSRAPPORT (`Shift+D`), avsnittet militär uppehållsflygning > 30 min. *Syntetiska spår* (KC-135, RC-135, P-8 och en C-17 utan känd roll) inlagda i en testdatabas – inte verklig trafik. Aktiviteten är märkt **bedömning**. | *Demonstration:* åldersvärden är satta i skärmdumpen för att visa blekningen. I drift bleknar symbol och namnetikett från 60 s utan ny position, ned till 20 % precis före borttagning. |

Ytterligare bilder av REGLAGE (nedre grupperna) finns i [docs/screenshots/reglage-grupper.png](docs/screenshots/reglage-grupper.png). Äldre skärmbilder ligger kvar i [docs/screenshots/](docs/screenshots/).

## Funktioner

### Kartlägen och lager

- **C2** – mörk radaryta med avståndsringar, H3-hexar och typade silhuetter (luftfartyg roterade efter kurs; fartyg efter kurs när de rör sig).
- **RUTNÄT** – alternativ Leaflet-vy med andel störda flygplan per ruta (GPSJAM-liknande).
- **DELAD** – båda vyerna sida vid sida, med synkad mitt och zoom. Växla med `V` eller KARTLÄGE i topplisten.
- Lager, alla med knapp och tangent: luftfartyg (`Q`), fartyg (`F`), spår bakom flygplan färgade efter NIC (`Shift+T`, 2/5/10 min i inställningarna), H3-hex bara för störda celler (`X`), avståndsringar (`R`), svepline/rutnät (`G`), larmmarkörer (`L`), spoofing (`P`), sannolikhetskarta (`K`), ATC-sektorer och CTR (`Z`, LFV), flygplatser (`Shift+F`, på från start), GNSS-referensstationer (`Shift+S`), parvisa horisontskärningar (`Ä`), störplatser från OSINT (`Shift+P`).
- Namnetiketter på luftfartyg och fartyg (`Shift+N`).
- **Åldersblekning:** mål utan ny position bleknar från 60 s (symbol och etikett) till 20 % precis före borttagning – flygplan efter 120 s, fartyg efter 10 min, förtöjda eller ankrade efter 20 min.
- Infokort vid hovring eller klick (typ, registrering, anrop, höjd, NIC/NACp, fartygsuppgifter m.m.). `Shift+Esc` stänger alla fastnålade kort. Flygplansfoton i målrutan kan slås av i inställningarna.

### Filter

- Luftfartyg: ALLA → MILITÄRA → STATLIGA → CIVILA (`J`). Militära har rosa kant, statliga (polis, kustbevakning, räddning, myndigheter) blå; GNSS-störda har alltid orange kant.
- Fartygstyper: stega med `Shift+J`, eller välj flera i REGLAGE (last, tank, passagerare, fiske, bogser/arbete, snabbgående, segel/fritid, myndighet/SAR/lots, militära, övriga, okänd typ).

### Störkällor och sannolikhetskarta

Var femte minut (eller direkt med `Shift+K`) räknas störkällor fram ur de senaste 45 minuternas flygplan. Punkter där ett plan går från rent (NIC ≥ 7) till stört (NIC < 7) eller tillbaka ligger på sändarens radiohorisont, som växer med flyghöjden. MLAT/TIS-B och flygplan under 3 000 ft tas bort. Varje källa får en 50 %- och 90 %-yta; skarpa skattningar (GOD/OSÄKER) visas som punkt med etikett, SÖKOMRÅDE bara som yta. En källa som flyttar sig stadigt (3–35 knop) markeras som rörlig, trolig fartygsburen, och kan få kandidatfartyg (ej bekräftade). OSINT-störplatser kan ge en svag förhandsvikt som data får övertrumfa (`Shift+O` redigerar listan).

**UTJÄMNAD KARTA** (`Shift+U`, på som standard, sparas i `prefs.json`): steglös räckvidd per ruta, mjuk avskärning av avvikande gränspassager och lätt utjämning av ytan före 50/90 %-områdena, så att bandmönstret försvinner. Vilka källor som visas och deras kvalitet kommer alltid från samma beräkning som i v0.5.0; den utjämnade punkten används bara om den ligger inom källans 50 %-område. AV ger exakt v0.5.0-utseendet. Det är en modellbaserad relativ sannolikhet, inte en kalibrerad. Metod: [docs/papers.md](docs/papers.md). Lokalisering sida vid sida: `Shift+L`.

### Larm och mål

- **P1** röd H3-cell eller P1-spoofing, **P2** gul cell eller spoofing, **P3** enskilt luftfartyg med låg NIC (P3 listas bara inom 400 km från pejlplatsen). Ingen blinkning.
- Bläddra med `Tab` / `Shift+Tab`, öppna detalj med `Enter`, stäng med `Esc`.
- Windows-notis för P1 nära pejlplatsen (standard 100 km), även med fönstret i bakgrunden.
- Kort ljudsignal vid nya larm (`Ö` tystar).
- Spoofing, skilt från störning: positionshopp, omöjlig fart, NIC OK men inkonsekvent position, cirkelmönster, flera plan på samma falska position; dessutom AIS-spoofing (tips). Se [docs/spoofing.md](docs/spoofing.md).

### Uppspelning

`Y` visar de senaste 24 timmarna ur den lokala databasen i stället för live. Tidslinje, spela/pausa (mellanslag), steg (`,` `.`) och tio steg (`[` `]`), första/sista (`Home`/`End`), hastighet 1×/10×/60× (`M` under uppspelning). Larm, spoofing, hexar och sannolikhetskarta följer den valda tidpunkten.

### Rapporter

- **Dygnsrapport** (`Shift+D`) skapas varje dygn kl. 21:00 UTC för de senaste 24 timmarna: nivå, röda/gula celler per område, störda luftfartyg, spoofing, sammanfattning, PDF och TXT. Bläddra mellan dygn med piltangenter.
- Från v0.6.0: avsnittet **militär uppehållsflygning över 30 min**. Listar militära luftfartyg som stannat i samma område mer än 30 minuter med lufttankning, signalspaning/telekrig, luftburen radarspaning, havsövervakning/ubåtsjakt eller liknande spaning (t.ex. KC-135, KC-46, A330 MRTT, RC-135, GlobalEye, RQ-4, MQ-9, P-8, P-3, Atlantique). Även typer utan känd roll tas med om de är militära och flyger racetrack, orbit eller lågt sökmönster över hav. För varje: anrop/hex/typ, område (centrum, havsområde, närmaste ort), start, slut, varaktighet och aktiviteten tydligt märkt **bedömning** med grund (typ och mönster). Stridsflyg, skolflyg och låg flygning vid flygplatser tas inte med. Bedömningen är en indikation, inte bekräftad.
- Rapportarkiv (`Shift+R`), händelsearkiv (`Shift+C`), lägesstatistik per område över 6/24/72 h (`T`).
- Export GeoJSON (`E`) och KML (`Shift+E`). En kort Bluesky-text (högst 300 tecken) skrivs till rapportmappen men postas aldrig automatiskt.

### Flygradio

Inbyggd spelare (`Shift+M`, på som standard) spelar Flygradio Lives öppna strömmar i STV. Ljudet går bara via en lokal genomkoppling på 127.0.0.1 (egen slumpad port, live-byten, ingen inspelning eller cache). Högst sex mottagare samtidigt; `Shift+A` minimerar dem till en docka. Av: LYSSNA öppnar flygradiolive.se i stället. Klicka på en flygplats eller ATC-sektor för frekvenser och LYSSNA.

### Källor

I REGLAGE kan varje flöde pausas och startas: ADS-B NÄT, AIS DIGITRAFFIC, AIS KYSTVERKET, AIS AISSTREAM, AIS AISHUB, AIS BARENTSWATCH, EGNA SENSORER, OSINT, GNSS-REFERENS och NOTAM. Pausad källa visas överstruken. Valet sparas i `feeds.json`. `I` hämtar en ny ADS-B-snapshot nu.

### Sensorer, inställningar och övriga fönster

- **SENSORER** (`N`, knapp i topplisten): valfritt antal egna mottagare (ADS-B SBS/TCP, AIS NMEA TCP/UDP, AIS JSON HTTP/WebSocket, GNSS). Placera på pejlplatsen, på en egen punkt eller via kartmenyn (`M` / högerklick).
- **INSTÄLLNINGAR** (`O`): nycklar, inbyggd flygradio, flygplansfoton, spårlängd, startguiden.
- OSINT-panel (`Å`): tips med källänk (NOTAM, sjövarningar/NAVTEX, rymdväder Kp, nyheter, valfri X-bevakning). Aldrig faktum.
- DEBUG (`U`): anslutningar, fel och sökvägar – inga nycklar.
- Zoom 5/20/50/100/200/500 km (`1`–`6`), hela bevakningsområdet (`7`), ringcentrum pejlplats eller karta (`C`), panorering med pilar eller `W` `A` `S` `D`, pejlplats `H`.

Bevakningsområdet är 53–71,5° N, 4–32° Ö (Norden, Baltikum, Skagerrak, Bottenviken, Finska viken). Mer i [docs/coverage.md](docs/coverage.md) och [docs/style.md](docs/style.md).

## Hur det fungerar

```mermaid
flowchart TD
  A[Öppna källor och egna sensorer] --> B[Inhämtning och normalisering]
  B --> C[Lokal SQLite]
  C --> D[NIC/NACp-flaggning och färskhetsfilter]
  D --> E[H3-aggregering per cell]
  D --> F[Spoofingregler]
  D --> G[Radiohorisont-pejling var 5:e min]
  E --> H[Karta, larm och status]
  F --> H
  G --> H
  C --> I[Uppspelning ur historik]
  H --> J[Dygnsrapport, arkiv och export]
  C --> J
```

1. **Inhämtning.** ADS-B hämtas främst från adsb.fi (reserv airplanes.live / adsb.lol, valfri OpenSky). AIS kommer från Digitraffic, Kystverket och – med nyckel – aisstream.io, plus valfri AISHub/BarentsWatch och egna mottagare. GNSS-referensstationer (RINEX/SNR från BKG), NOTAM, sjövarningar och rymdväder hämtas som kompletterande lager och OSINT-tips. Allt skrivs till den lokala databasen. Ingen SDR eller IQ-fil används.

2. **Flaggning.** Ett luftfartyg räknas som stört när NIC ligger under den inlärda baslinjen för just den transpondern eller typen (aldrig högre tröskel än 7), eller när NACp är under 8 om fältet finns. Utan mogen baslinje gäller NIC &lt; 7. MLAT- och TIS-B-positioner räknas inte. Plan som aldrig rapporterar NIC är varken bra eller dåliga. Ett urval korsvalideras mot en andra ADS-B-källa när taket tillåter; se [docs/confidence.md](docs/confidence.md).

3. **H3-aggregering.** Andelen störda i en cell följer GPSJAM-formeln `100 * max(0, n_bad - 1) / (n_good + n_bad)`. Röda och gula celler driver P1/P2-larm och dygnsrapporten.

4. **Pejling.** Övergångar rent ↔ stört behandlas som mätpunkter på radiohorisonten. En robust passning per kluster ger en sannolikhetsyta och 50/90 %-områden (med eller utan utjämning, se ovan). Resultatet ritas på kartan och sparas för uppspelning och rapporter.

5. **Presentation.** API:et matar C2-kartan (MapLibre), larmlistan, uppspelningen och dygnsrapporten. Rapporten vid 21:00 UTC sammanfattar dygnet och, från v0.6.0, bedömer militär uppehållsflygning.

## Tangenter

Alla funktioner finns också som knapp i REGLAGE (`B`). Under uppspelning gäller uppspelningsraden; `I` hämtar då inte live.

| Tangent | Funktion |
| --- | --- |
| `1`–`6` / `7` | Zoom 5–500 km / hela regionen |
| `+` `-` | Zooma in / ut |
| Pilar, `W` `A` `S` `D` | Panorera |
| `H` / `Shift+H` | Pejlplats / ange pejlplats |
| `C` | Ringcentrum: pejlplats eller karta |
| `V` | Växla C2 / RUTNÄT / DELAD |
| `Q` `F` `X` `R` `G` `L` `P` `K` | Lager: flyg, fartyg, hex, ringar, svep, larm, spoofing, sannolikhet |
| `Shift+T` `Shift+N` `Shift+S` `Shift+F` `Z` `Ä` | Spår, namnetiketter, referensstationer, flygplatser, ATC, skärningar |
| `J` / `Shift+J` | Filter luftfartyg / fartygstyp |
| `Shift+K` / `Shift+U` | Räkna om störkällor / utjämnad karta på/av |
| `Shift+P` / `Shift+O` / `Shift+L` | Störplatser, redigera störplatser, lokalisering |
| `Tab` / `Shift+Tab` / `Enter` / `Esc` | Nästa/föregående larm, detalj, stäng |
| `Y`, mellanslag, `,` `.` `[` `]`, `Home` `End`, `M` | Uppspelning (hastighet bara under historik) |
| `Shift+D` `Shift+R` `Shift+C` `T` | Dygnsrapport, rapportarkiv, händelsearkiv, lägesstatistik |
| `E` / `Shift+E` / `I` | GeoJSON, KML, hämta nu |
| `Shift+M` / `Shift+A` | Inbyggd flygradio / minimera alla mottagare |
| `O` `N` `U` `Ö` `Å` `Shift+G` `B` `?` | Inställningar, sensorer, debug, ljud, OSINT, startguide, reglage, hjälp |
| `Shift+Esc` | Stäng eller visa målrutor |
| `M` (utan historik) | Kartmeny i mittpunkten (annars högerklick) |

## Kända begränsningar

- Pejlingen ger ett sökområde, inte en exakt position. Modellen antar 30 m antennhöjd och en räckvidd mellan 60 och 600 km. Med få gränspassager blir resultatet bara ett sökområde. Enstaka falska källor kan synas i täckningens utkant eller där två källor överlappar.
- UTJÄMNAD KARTA tar ungefär två till tre gånger längre tid (några till drygt femton sekunder). På inspelad data flyttade sig punkterna 0–29 km; några källor behåller v0.5.0-läget.
- Uppehållsdetektionen i dygnsrapporten är en bedömning utifrån typ och flygmönster, testad på syntetiska spår. Den är inte en bekräftad aktivitetsrapport.
- GNSS-referensstationer (X4) behöver några timmars hämtningar innan SNR-avvikelser blir meningsfulla.
- Landmodellen för AIS-spoofing är grov; alla sådana larm är tips.
- NOTAM och navigationsvarningar läses från offentliga sidor och kan behöva justeras om sidorna ändras.
- ATC-sektorer finns bara för Sverige (grannländerna saknar motsvarande fria data).
- Flygradio Lives strömmar sänds bara när deras mottagare är igång. Deras server skickar ett dubbelt CORS-huvud som webbläsaren avvisar; därför går ljudet via STV:s lokala genomkoppling på 127.0.0.1. Inget spelas in eller cachas. Högst sex mottagare. Den tar bara emot Flygradio Lives stationsnamn och är ingen öppen proxy.
- aisstream.io stängs 31 december 2026. Utan nyckel saknas AIS på väst- och sydkusten.
- Installationsfilen är osignerad (SmartScreen kan varna).

## Kommande arbete

- **Nästa version:** bland annat tidsmönster för hur en störning utvecklas – uppskjutit från v0.6.0.
- **v0.7.0:** stöd för fler plattformar utöver Windows-installationsfilen (källkoden körs redan på Linux).

Äldre versionsanteckningar finns i git-historiken och i [docs/v040.md](docs/v040.md).

## Datakällor, licenser och tack

| Källa | Används till | Villkor |
|---|---|---|
| [adsb.fi](https://adsb.fi/) open data | ADS-B, primärkälla | Fri, personligt/icke-kommersiellt bruk, 1 anrop/s |
| [airplanes.live](https://airplanes.live/), [adsb.lol](https://adsb.lol/) | ADS-B-reserv och korsvalidering | Fri, med anropsgränser |
| [Fintraffic Digitraffic](https://www.digitraffic.fi/) | AIS Östersjön, Bottniska och Finska viken | CC BY 4.0 |
| [Kystverket](https://www.kystverket.no/), [BarentsWatch](https://www.barentswatch.no/) | AIS Norges kust | NLOD / egna villkor (BarentsWatch kräver eget konto) |
| [aisstream.io](https://aisstream.io/) | AIS västkusten (till 31 dec 2026) | Egen nyckel |
| [AISHub](https://www.aishub.net/) | AIS mot egen delad mottagare | Egen mottagare krävs |
| [BKG / EUREF / IGS](https://igs.bkg.bund.de/) | GNSS-referensstationer (RINEX, SNR) | Öppna data, källa anges |
| [FAA NOTAM Search](https://notams.aim.faa.gov/notamSearch/) | NOTAM för FIR runt Östersjön | Offentlig sökning, högst en gång per halvtimme |
| [Sjöfartsverket](https://navvarn.sjofartsverket.se/) | Navigationsvarningar/NAVTEX | Offentliga varningar |
| [NOAA SWPC](https://www.swpc.noaa.gov/) | Rymdväder (Kp) | Public domain |
| [LFV](https://www.lfv.se/) | Luftrum, ATC-sektorer och restriktionsområden | CC BY 4.0 |
| [Flygradio Live](https://flygradiolive.se/) | Stationslista och öppna strömmar | Lokal genomkoppling på 127.0.0.1, bara live-byten; STV spelar inte in, cachar eller sparar |
| [OurAirports](https://ourairports.com/) | Flygplatser och frekvenser | Public domain |
| [Planespotters.net](https://www.planespotters.net/) | Flygplansfoton i målrutan | Fotografen krediteras; bilden hämtas från Planespotters, svaret sparas högst 24 h |
| [OpenFreeMap](https://openfreemap.org/) / OpenStreetMap | Bakgrundskarta | ODbL (© OpenStreetMap-bidragsgivare) |
| Nyhetsflöden: Sveriges Radio Ekot, DN, Yle, DR, ERR, LSM, Notes from Poland | OSINT-tips med länk | Rubrik och länk till källan |

Programvara: FastAPI, SQLite, MapLibre GL JS, Leaflet, H3, PyInstaller och Inno Setup – alla fria/öppna.

## Dokumentation

- [docs/adsb-architecture.md](docs/adsb-architecture.md) — ADS-B-pipeline, NIC/NACp, H3
- [docs/ais.md](docs/ais.md) — AIS-källor och nycklar
- [docs/coverage.md](docs/coverage.md) — bevakningsområde och lagringstid
- [docs/papers.md](docs/papers.md) — pejling, utjämnad karta, validering
- [docs/confidence.md](docs/confidence.md) — konfidens, NIC-baslinje, korsvalidering
- [docs/spoofing.md](docs/spoofing.md) — spoofing, skild från störning
- [docs/daily-report.md](docs/daily-report.md) — dygnsrapport
- [docs/sensorer.md](docs/sensorer.md) — egna mottagare och inställningar
- [docs/home.md](docs/home.md) — pejlplats
- [docs/style.md](docs/style.md) — gränssnitt och tangenter
- [docs/brand.md](docs/brand.md) — logotyp och färger
- [docs/windows-installer.md](docs/windows-installer.md) — bygge av installationsfilen

## Körning från källkod

Windows 10/11 (eller Linux/macOS), Python **3.11+**. Ingen SDR krävs.

```powershell
git clone https://github.com/JejDee1/storningsverket.git
cd storningsverket
Copy-Item config.example.yaml config.yaml
.\scripts\start.ps1
```

Öppna [http://127.0.0.1:8000](http://127.0.0.1:8000). Avsluta med `Ctrl+C` eller `.\scripts\stop.ps1`. Valfri start vid inloggning: `.\scripts\register-task.ps1`. Docker finns som alternativ, inte som rekommenderad körning.

Tester: `python -m pip install -e ".[dev]"` och `python -m pytest`. En CI-mall ligger i [docs/github-actions-ci.yml](docs/github-actions-ci.yml).

Sökvägar vid körning från källkod: `config.yaml` (eller `STV_CONFIG`), datakatalog `data/` (eller `STV_DATA_DIR`), databas `data/stv.sqlite`.

## Licens

[MIT](LICENSE). Indikationer, inte bevis. Inte avsett för navigering.

---

# Störningsverket – Pejl m/26 (English)

A local, free/open-source monitor for GNSS jamming and spoofing over Sweden and the Baltic region. It flags degraded civil ADS-B (NIC/NACp) and AIS, aggregates cells, and estimates jammer locations from radio-horizon transitions. It runs on a ordinary Windows PC with SQLite and a dark C2 dashboard at http://127.0.0.1:8000 — no cloud, no radio hardware, no paid APIs. Not an official system and not affiliated with the Swedish Armed Forces.

Current release: **v0.6.0** ([latest](https://github.com/JejDee1/storningsverket/releases/latest)). Install `StorningsverketPejl-Setup-0.6.0.exe` (the installer is unsigned; Windows SmartScreen may warn — *More info* → *Run anyway*), or unpack the portable zip and run `StorningsverketPejl.exe` together with its `_internal` folder. Put an optional aisstream.io key only in **INSTÄLLNINGAR** (O), in local `keys.json`, or in the `AISSTREAM_API_KEY` environment variable on your machine — never commit or paste a real key. The Swedish sections above describe features, data flow, shortcuts and limitations.

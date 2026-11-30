# Störningsverket: AIS-ingest

Fria källor, ingen nyckel i standardläget. Flightradar24 och betal-AIS används inte.

## Digitraffic (Fintraffic)

- Dokumentation: [Marine traffic](https://www.digitraffic.fi/en/marine-traffic/)
- Positions-API: `https://meri.digitraffic.fi/api/ais/v1/locations` (GeoJSON, koordinater `[lon, lat]`, tid i `timestampExternal` som Unix-ms)
- Fartygsmetadata: `https://meri.digitraffic.fi/api/ais/v1/vessels`
- Villkor: [Instructions](https://www.digitraffic.fi/en/support/instructions/) — `Accept-Encoding: gzip` är obligatoriskt (annars HTTP 406); headern `Digitraffic-User` ska identifiera applikationen, inte en person. Utan headern är taket 60 anrop/minut per IP för meri.digitraffic.fi v1.
- Licens: Creative Commons Attribution 4.0 (CC BY 4.0). Ange Fintraffic/Digitraffic som källa.

Digitraffic täcker finska farvatten. Från Fotskäl (57.70 N, 12.40 E) når standard-AIS-radien 400 NM in i södra Bottenhavet/Skärgårdshavet; den typiska ADS-B-radien 250 NM räcker oftast inte.

## Kystverket (Kystverket / Norwegian Coastal Administration)

- Dokumentation: [Access to AIS data](https://www.kystverket.no/en/sea-transport-and-ports/ais/access-to-ais-data/)
- Öppen TCP-ström: `153.44.253.27:5631`, NMEA AIVDM/AIVDO i IEC 62320-1, utan registrering.
- Täckning: norsk ekonomisk zon m.m. Den öppna matningen **utesluter** fiskefartyg under 15 m och fritidsfartyg under 45 m.
- Licens: [Norsk lisens for offentlige data (NLOD)](https://data.norge.no/nlod/en/2.0). Extern användning ska kreditera Kystverket.

Från v0.3.2 håller `serve` en **bestående anslutning** öppen (återanslutning 5 s upp till 2 min) och sparar senaste position per MMSI; AIS-hämtningen varje minut tar med fartyg som hörts de senaste 15 minuterna. `stv ingest-ais --once` tar i stället ett kort stickprov (standard 8 s). Positionsrapporter (typ 1, 2, 3, 18, 19) och fartygsdata (typ 5, 24) används.

**Rättat i v0.3.2:** Kystverket skickar rader med talarkoden `!BSVDM` (basstation) och ett IEC-taggblock före, t.ex. `\s:2573555,c:1764531240*0B\!BSVDM,…`. Tidigare versioner godtog bara `!AIVDM` och kastade därför **alla** Kystverket-rader – källan gav alltid 0 fartyg även när anslutningen fungerade. Nu godtas alla talarkoder (`!xxVDM`/`!xxVDO`) och flerdelade meddelanden hålls isär per mottagarstation.

## aisstream.io (gratis nyckel)

Digitraffic täcker bara Östersjön och Kystverket når inte alltid fram. För Skagerrak, Kattegatt, västkusten, Norge och resten av regionen används den kostnadsfria WebSocket-tjänsten **aisstream.io**.

- Dokumentation: [aisstream.io/documentation](https://aisstream.io/documentation). Gratis; konto skapas genom inloggning med GitHub, därefter *API Keys → Create*.
- Adress: `wss://stream.aisstream.io/v0/stream`. STV prenumererar på **en** rektangel. Från v0.3 är det bevakningsområdet `coverage.bbox` (standard 53–71,5° N, 4–32° Ö, se [coverage.md](coverage.md)) när `coverage.ais_follow` är på; annars `ais.aisstream_bbox` (55,3–59,7° N, 9,6–13,2° Ö).
- Meddelanden: positionsrapporter klass A och B samt `ShipStaticData` för namn, fartygstyp, anropssignal, IMO-nummer och destination (visas i infokortet).
- I `serve` körs en bakgrundsklient som håller en enda anslutning öppen och sparar senaste position per MMSI; AIS-hämtningen varje minut tar med fartyg som hörts de senaste 15 minuterna. Handskakningen mot aisstream tar ofta **13–36 sekunder** (uppmätt 2026-11-30). v0.3.1 gav upp efter 15 s och väntade sedan allt längre (upp till 5 min) – på många datorer kom anslutningen därför aldrig upp. Från v0.3.2 väntar STV upp till 90 s på handskakningen och högst 60 s mellan försöken. `stv ingest-ais --once` lyssnar i stället `ais.aisstream_seconds` (20 s).
- **Utan nyckel är aisstream helt avstängt** — ingen anslutning görs och inget fel visas.

### Lägga in nyckeln på Windows

Nyckeln ska **aldrig** ligga i git-repot eller i installationsfilen. Välj ett av sätten:

1. **Miljövariabel (rekommenderas).** Öppna PowerShell och kör (byt ut texten mot din nyckel):

   ```powershell
   [Environment]::SetEnvironmentVariable("AISSTREAM_API_KEY", "din-nyckel-här", "User")
   ```

   Logga ut och in igen (eller starta om STV) så att variabeln läses. Alternativt: *Start → "miljövariabler" → Redigera miljövariabler för ditt konto → Ny…*, namn `AISSTREAM_API_KEY`.
2. **Konfigurationsfil.** Lägg nyckeln i `%LOCALAPPDATA%\Storningsverket\config.yaml` (installerad version) eller `config.yaml` i projektmappen:

   ```yaml
   ais:
     aisstream_key: "din-nyckel-här"
   ```

   Filen ligger bara på din dator. `config.yaml` finns i `.gitignore`.

Ordning: `ais.aisstream_key` i config går före `AISSTREAM_API_KEY`, som går före den äldre `STV_AISSTREAM_KEY`. Nyckeln skrivs aldrig till databasen, loggar eller API-svar; `/api/status` visar bara `configured: true/false`, antal fartyg och eventuellt fel.

### Kända begränsningar

aisstream.io är en gratistjänst utan garanti. Under 2026 har det periodvis rapporterats utgångna certifikat, handskakningar som tar för lång tid och anslutningar som stängs strax efter prenumerationen när tjänsten är hårt belastad ([aisstream/issues](https://github.com/aisstream/issues/issues)). STV hanterar det genom att återansluta med växande väntetid och fortsätta med övriga källor under tiden. Tjänsten tillåter i praktiken bara **en** samtidig anslutning per nyckel; kör samma nyckel i två program (eller två datorer) samtidigt så kopplar tjänsten ner eller låter handskakningen gå ut för den ena. STV använder en.

## Status per källa (v0.3.2)

Statusfältet har fältet **AIS** (klickbart – öppnar INSTÄLLNINGAR):

- `AIS DT+KV+AS` (grönt) – förkortningar för källor som levererar fartyg: DT Digitraffic, KV Kystverket, AS aisstream, BW BarentsWatch, AH AISHub.
- `AIS BARA ÖSTERSJÖN` (gult) – bara Digitraffic levererar. Då syns inga fartyg på västkusten, i Nordsjön eller längs Norge.
- Muspekaren visar varje källa med läge, antal och senaste fel.

I **INSTÄLLNINGAR → AIS-KÄLLOR** listas varje källa med täckningsområde och läge: **LEVERERAR** (n fartyg), **ANSLUTEN**, **FEL** (med orsak på svenska, t.ex. ”ingen kontakt (tidsgräns) – brandvägg eller nätet blockerar port 5631?”) eller **AV** (ingen nyckel / avstängd). Under listan står ett tips om vad som saknas för att få hela Skandinavien. Samma data finns i `GET /api/status` under `ais.sources` – nycklar visas aldrig.

## Körning

```powershell
.\.venv\Scripts\python.exe -m storningsverket ingest-ais --once
```

Dashboarden visar lagret **fartyg** (tangent `V`), statusfältet `VS`. API: `GET /api/vessels`.

Verifierat 2026-11-30 (Europe/Stockholm): Digitraffic svarade med **435** fartyg inom 400 NM från Fotskäl (ungefär 57.4–63.3 N, 17.0–24.7 E). Kystverkets TCP-port 5631 kunde inte nås från utvecklingsmiljön (anslutningstimeout); koden finns kvar och kan fungera från en annan nätsökväg, t.ex. Joels Windows-PC.

## Infokort: fartygstyp och flagga (v0.3)

- **Fartygstyp** översätts från AIS-koden till svenska, t.ex. 30 Fiskefartyg, 52 Bogserbåt, 60–69 Passagerarfartyg, 70–79 Lastfartyg, 80–89 Tankfartyg; andra siffran 1–4 anger farligt gods kategori A–D.
- **Flagga** härleds ur MMSI-numrets MID (de tre första siffrorna, t.ex. 265/266 Sverige, 230 Finland, 257–259 Norge) med en inbyggd tabell (`src/storningsverket/data/mid.csv`, ITU-listan, CC0).
- Digitraffic och Kystverket levererar också anrop, IMO och destination när fartyget sänder dem.

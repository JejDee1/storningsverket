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

Klienten tar ett kort stickprov (standard 8 s) per poll och behåller positionsrapporter (typ 1, 2, 3, 18, 19) inom `ais.radius_nm`.

## Valfri aisstream.io

- Dokumentation: [aisstream.io/documentation](https://aisstream.io/documentation)
- WebSocket `wss://stream.aisstream.io/v0/stream`. Kräver API-nyckel (konto via GitHub). Sätt `ais.aisstream_key` eller miljövariabeln `STV_AISSTREAM_KEY`. Ingen nyckel skapas i det här projektet.

## Körning

```powershell
.\.venv\Scripts\python.exe -m storningsverket ingest-ais --once
```

Dashboarden visar lagret **fartyg** (tangent `V`), statusfältet `VS`. API: `GET /api/vessels`.

Verifierat 2026-11-30 (Europe/Stockholm): Digitraffic svarade med **435** fartyg inom 400 NM från Fotskäl (ungefär 57.4–63.3 N, 17.0–24.7 E). Kystverkets TCP-port 5631 kunde inte nås från utvecklingsmiljön (anslutningstimeout); koden finns kvar och kan fungera från en annan nätsökväg, t.ex. Joels Windows-PC.

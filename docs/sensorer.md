# Inställningar: AIS-nycklar och egna sensorer

Öppna **INSTÄLLNINGAR** med knappen i topplisten, knappen i **REGLAGE** (DATA) eller tangenten **`O`**. Allt du ändrar här gäller direkt – ingen omstart. **SENSORER** i REGLAGE öppnar samma ruta vid sensorerna.

## AIS-nycklar

| Källa | Vad du behöver | Var du får det |
| --- | --- | --- |
| aisstream.io | API-nyckel (gratis) | Logga in på <https://aisstream.io> → *API Keys* |
| BarentsWatch (Kystverket, Norge) | Klient-id och klienthemlighet (gratis, scope `ais`) | <https://www.barentswatch.no/minside/> → *API-klienter* |
| AISHub | Användarnamn (kräver att du delar en egen AIS-mottagare) | <https://www.aishub.net/join-us> |

Per källa: skriv in värdena, tryck **TESTA** (kontrollerar mot tjänsten utan att spara), **SPARA** eller **TA BORT**.

- Fälten är lösenordsfält. Ett sparat värde visas aldrig igen – bara ”SPARAD I APPEN”, ”FRÅN MILJÖVARIABEL” eller ”FRÅN CONFIG.YAML”.
- Nycklar skrivs aldrig till loggar, `config.yaml` eller API-svar.
- De sparas i `keys.json` bredvid `config.yaml`, på Windows `%LOCALAPPDATA%\Storningsverket\keys.json`. På Windows krypteras de med DPAPI (bara ditt Windows-konto kan läsa dem); på andra system sparas filen med rättighet 0600.
- Miljövariabeln **`AISSTREAM_API_KEY`** fungerar som förut. Ordning: nyckel sparad i appen → `config.yaml` → miljövariabel. Tar du bort nyckeln i appen används miljövariabeln igen.
- BarentsWatch: `BARENTSWATCH_CLIENT_ID` och `BARENTSWATCH_CLIENT_SECRET`; AISHub: `AISHUB_USERNAME`. AISHub frågas högst en gång per minut (tjänstens villkor).

## Egna sensorer (valfritt)

En **sensor** är en egen mottagare: en ADS-B-mottagare (t.ex. RTL-SDR med readsb eller dump1090) och/eller en AIS-mottagare (AIS-catcher, rtl-ais). Programmet fungerar lika bra utan.

| Familj | Typ | Standardport/adress | Exempel |
| --- | --- | --- | --- |
| ADS-B | BEAST | TCP 30005 | readsb / dump1090-fa `--net` |
| ADS-B | SBS (BaseStation) | TCP 30003 | readsb, dump1090, Virtual Radar Server |
| ADS-B | JSON | `http://127.0.0.1:8080/data/aircraft.json` | tar1090 / readsb `--write-json` |
| AIS | NMEA TCP | TCP 10110 | AIS-catcher `-S <ip> 10110`, rtl-ais |
| AIS | NMEA UDP | UDP 10110 (STV lyssnar) | AIS-catcher `-u 127.0.0.1 10110`, rtl-ais `-h 127.0.0.1 -P 10110` |

1. Välj typ, värd och port (eller URL för JSON).
2. **TESTA ANSLUTNING** lyssnar några sekunder och visar t.ex. ”OK: 214 meddelanden, 12 flygplan”, eller ett svenskt fel som ”anslutning nekad – kör readsb/AIS-catcher med nätverksutgång?”.
3. **SPARA SENSORER**. Sensorn startar direkt och sparas i `config.yaml` (blocket `receivers:`).

Statusraden visar **SENSOR**: av, ansluten, tar emot (antal mål) eller fel.

### Sammanslagning med nätkällorna

Flygplan från egen sensor och från adsb.fi/adsb.lol slås ihop på ICAO-adressen: egen sensors position, höjd, fart och NIC/NACp vinner, nätkällan fyller i typ, registrering och operatör. Fartyg slås ihop på MMSI. Källan syns i infokortet (”egen:beast”, ”egen:sbs”, ”egen:nmea-udp” …). Om nätet är nere används bara den egna sensorn.

## Sensorplats

Varje sensor har en **sensorplats** (namn, latitud, longitud, antennhöjd). Standard är **samma som pejlplats** – då följer sensorn med när du byter pejlplats. Sensorplatsen används för ADS-B-avkodningen (lokal CPR-position och rimlighetskontroll, max 700 km) och visas på kartan.

Sätt sensorplatsen på något av dessa sätt:

- **Högerklick på kartan** (eller långt tryck) → **ANGE SENSORPLATS HÄR: ADS-B** eller **AIS**. En aktiv sensor flyttas direkt och sparas. Är sensorn avstängd (”(NY)”) öppnas INSTÄLLNINGAR med platsen ifylld – välj typ och tryck SPARA SENSORER.
- I INSTÄLLNINGAR: välj **EGEN SENSORPLATS**, skriv namn och koordinater, eller tryck **KARTANS MITT**.
- Tillbaka: välj **SAMMA SOM PEJLPLATS**.

Varje sensor visas på kartan i C2, RUTNÄT och DELAD som en gul triangel med namn. Håll muspekaren över den för ett infokort (status, sensorplats, antennhöjd, källa, antal meddelanden).

Det finns en ADS-B-sensor och en AIS-sensor (en per familj).

```yaml
receivers:       # sensorer
  adsb:
    kind: beast          # av | beast | sbs | json
    host: "127.0.0.1"
    port: 30005
    url: ""
    position: egen       # hem = samma som pejlplats, egen = egen sensorplats nedan
    name: "Taket"
    lat: 57.71
    lon: 12.45
    alt_m: 120
  ais:
    kind: udp            # av | tcp | udp
    host: "127.0.0.1"
    port: 10110
    url: ""
    position: hem
```

## Färger på flygplan

Flygplanssymbolerna är vektorsiluetter (skarpa på alla skärmar). Kanten visar störning (grön = normal, orange = GNSS-störd). Fyllnad och färg visar ägare:

| Kategori | Utseende | Hur det avgörs |
| --- | --- | --- |
| Civil | mörk fyllnad | allt annat |
| Militär | mörkröd fyllnad, rosa kant | militärflagga i adsb.fi/adsb.lol (`dbFlags`), annars känt militärt anrop (t.ex. SVF, NATO, RCH) eller operatör |
| Statlig | mörkblå fyllnad, blå kant | anrop/operatör: Kustbevakningen (KBV), polis, räddning (SAR), myndigheter |

Störda flygplan har alltid orange kant. **`J`** eller REGLAGE → **VISA: ALLA** stegar ALLA → MILITÄRA → STATLIGA → CIVILA (sparas i webbläsaren, visas i statusraden).

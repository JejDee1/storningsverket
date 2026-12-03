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

## Egna sensorer (valfritt) – så många du vill

En **sensor** är en egen mottagare: en ADS-B-mottagare (t.ex. RTL-SDR med readsb eller dump1090) eller en AIS-mottagare (AIS-catcher, rtl-ais). Programmet fungerar lika bra utan. Från v0.3.3 kan du lägga in **hur många sensorer som helst**, blandat ADS-B och AIS.

| Familj | Typ | Standardport/adress | Exempel |
| --- | --- | --- | --- |
| ADS-B | BEAST | TCP 30005 | readsb / dump1090-fa `--net` |
| ADS-B | SBS (BaseStation) | TCP 30003 | readsb, dump1090, Virtual Radar Server |
| ADS-B | JSON | `http://127.0.0.1:8080/data/aircraft.json` | tar1090 / readsb `--write-json` |
| AIS | NMEA TCP | TCP 10110 | AIS-catcher `-S <ip> 10110`, rtl-ais |
| AIS | NMEA UDP | UDP 10110 (STV lyssnar) | AIS-catcher `-u 127.0.0.1 10110`, rtl-ais `-h 127.0.0.1 -P 10110` |

I **INSTÄLLNINGAR → SENSORER** visas först **en** rad. Tryck **LÄGG TILL SENSOR** (eller **`Alt+N`**) för att få ytterligare en rad, och så vidare. Varje rad har:

1. **Namn** (t.ex. ”Taket”), **typ**, **värd** och **port** (eller URL för JSON).
2. **Sensorplats:** SAMMA SOM PEJLPLATS eller EGEN med platsnamn, latitud, longitud och antennhöjd, eller **KARTANS MITT**.
3. **TESTA ANSLUTNING** lyssnar några sekunder och visar t.ex. ”OK: 214 meddelanden, 12 flygplan”, eller ett svenskt fel som ”anslutning nekad – kör readsb/AIS-catcher med nätverksutgång?”.
4. **TA BORT** frågar ”Ta bort sensorn?” – JA tar bort den (Esc eller NEJ ångrar).

**SPARA SENSORER** (eller **Enter** i ett fält) startar alla sensorer direkt och sparar dem i `config.yaml` (listan `sensors:`). Oförändrade sensorer behåller sin anslutning. Varje rad visar status: AV, ANSLUTER, ANSLUTEN, **LEVERERAR** (antal mål och meddelanden), FELAKTIGA rader eller FEL. Två sensorer kan inte lyssna på samma UDP-port.

Statusraden visar **SENSORER ok/på · N MÅL**; håll muspekaren över fältet för en rad per sensor, klicka (eller Enter) för att öppna sensorinställningarna.

### Uppgradering från v0.3.1/v0.3.2

Det gamla blocket `receivers:` (en ADS-B- och en AIS-sensor) flyttas automatiskt till listan `sensors:` vid första start, med typ, adress och sensorplats oförändrade. En kopia av den gamla filen sparas som `config.yaml.fore-0.4.0.bak`.

### Sammanslagning med nätkällorna

Flygplan från egna sensorer och från adsb.fi/adsb.lol slås ihop på ICAO-adressen: egen sensors position, höjd, fart och NIC/NACp vinner, nätkällan fyller i typ, registrering och operatör. Ser flera egna sensorer samma flygplan används den färskaste positionen. Fartyg slås ihop på MMSI. Källan syns i infokortet med sensorns namn, t.ex. ”egen BEAST (Taket) + adsb.fi” eller ”egen NMEA UDP (Hamnen) + egen NMEA TCP (Fyren)”. Om nätet är nere används bara de egna sensorerna. Rader med fel NMEA-kontrollsumma och BEAST-ramar med fel CRC kastas och räknas som FELAKTIGA.

## Sensorplats

Varje sensor har en **sensorplats** (namn, latitud, longitud, antennhöjd). Standard är **samma som pejlplats** – då följer sensorn med när du byter pejlplats. Sensorplatsen används för ADS-B-avkodningen (lokal CPR-position och rimlighetskontroll, max 700 km) och visas på kartan.

Sätt sensorplatsen på något av dessa sätt:

- **Högerklick på kartan** (eller långt tryck) → **ANGE SENSORPLATS HÄR ▸** → en undermeny med alla sensorer och **NY SENSOR HÄR**. En sparad sensor flyttas direkt. NY SENSOR HÄR öppnar INSTÄLLNINGAR med en ny rad där platsen är ifylld – välj typ och tryck SPARA SENSORER.
- **Tangentbord:** **`M`** öppnar kartmenyn vid kartans mitt (REGLAGE → KARTMENY). Pil upp/ned väljer, **pil höger** öppnar undermenyn, pil vänster/Esc stänger, **Enter** väljer.
- I INSTÄLLNINGAR: välj **EGEN SENSORPLATS**, skriv namn och koordinater, eller tryck **KARTANS MITT**.
- Tillbaka: välj **SAMMA SOM PEJLPLATS**.

Varje sensor visas på kartan i C2, RUTNÄT och DELAD som en gul triangel med namn (sensorer på samma plats delar etikett). Håll muspekaren över den för ett infokort (nummer, namn, typ, status, sensorplats, antennhöjd, antal mål, meddelanden och felaktiga rader).

```yaml
sensors:
  - id: taket
    name: "Taket"
    kind: beast          # av | beast | sbs | json | nmea-tcp | nmea-udp
    host: "192.168.1.20"
    port: 30005
    position: egen       # hem = samma som pejlplats, egen = egen sensorplats nedan
    place_name: "Taket"
    lat: 57.71
    lon: 12.45
    alt_m: 120
  - id: hamnen
    name: "Hamnen AIS"
    kind: nmea-udp
    host: "0.0.0.0"
    port: 10110
    position: hem
```

### Testa utan egna mottagare: `scripts/sim_sensors.py`

Simulatorn skickar riktiga protokoll: BEAST (binära Mode S-ramar med identitet, position, fart och status, även med lågt NIC), SBS på 30003, readsb-JSON över HTTP och AIS `!AIVDM` (typ 1/2/3/5/18/24) över TCP och UDP, med rörliga mål runt olika sensorplatser, skräpdata, en sensor som tappar anslutningen och kommer tillbaka, en stängd port, mål som också syns hos adsb.fi och ett stört område (NIC 0) som ska ge larm.

```sh
python scripts/sim_sensors.py serve --minutes 15          # starta simulerade mottagare
python scripts/sim_sensors.py check http://127.0.0.1:8000/ --apply   # lägg in sensorerna och kontrollera
```

## Färger på flygplan

Flygplanssymbolerna är vektorsiluetter (skarpa på alla skärmar). Kanten visar störning (grön = normal, orange = GNSS-störd). Fyllnad och färg visar ägare:

| Kategori | Utseende | Hur det avgörs |
| --- | --- | --- |
| Civil | mörk fyllnad | allt annat |
| Militär | mörkröd fyllnad, rosa kant | militärflagga i adsb.fi/adsb.lol (`dbFlags`), annars känt militärt anrop (t.ex. SVF, NATO, RCH) eller operatör |
| Statlig | mörkblå fyllnad, blå kant | anrop/operatör: Kustbevakningen (KBV), polis, räddning (SAR), myndigheter |

Störda flygplan har alltid orange kant. **`J`** eller REGLAGE → **VISA: ALLA** stegar ALLA → MILITÄRA → STATLIGA → CIVILA (sparas i webbläsaren, visas i statusraden).

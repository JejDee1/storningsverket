# Bevakningsområde – hela Östersjöregionen (v0.3)

Från v0.3.0 bevakar STV hela regionen kring Östersjön, inte bara 250 NM runt Fotskäl. **Fotskäl är fortfarande pejlplats** (ändras med Ange pejlplats här): avståndsringar (i läge PEJLPLATS), BRG/RNG, Windows-notiser och P3-larmradien räknas därifrån.

## Rutan

Standard i `config.yaml` → `coverage.bbox`:

```yaml
coverage:
  bbox: [[53.0, 4.0], [71.5, 32.0]]   # [[syd, väst], [nord, öst]]
```

| Gräns | Värde | Ungefär |
| --- | --- | --- |
| Syd | 53,0° N | Tyska och polska Östersjökusten (Rostock, Gdańsk) |
| Nord | 71,5° N | Nordkap, Hammerfest |
| Väst | 4,0° Ö | Norska västkusten (Bergen), östra Nordsjön |
| Öst | 32,0° Ö | Finska viken, S:t Petersburg, Kolahalvöns västra del |

Det täcker Sverige, Norge, Finland, Danmark, Estland, Lettland, Litauen, Kaliningrad och norra Polen/Tyskland samt Skagerrak, Kattegatt, Bottenviken och Finska viken.

Tangent **7** (eller REGLAGE → REGION) visar hela rutan. Tangent **6** zoomar 500 km runt pejlplatsen.

## ADS-B – rutnät av punktfrågor

De fria källorna svarar på `/lat/{lat}/lon/{lon}/dist/{nm}` med högst 250 NM radie. Rutan täcks därför av cirklar (250 NM) vars inskrivna kvadrater lägger rutan utan luckor: **11 frågor** för standardrutan. Svaren slås ihop per ICAO-hex; om flera rutor ser samma flygplan vinner den färskaste positionen.

| Källa | Användning | Gräns som respekteras |
| --- | --- | --- |
| adsb.fi (öppen data) | Primär för alla rutor | 1 fråga/s (STV väntar mellan frågorna) |
| airplanes.live | Reserv per ruta om adsb.fi fallerar | 1 fråga/s |
| adsb.lol | **Inte** för rutorna – bara korsvalideringen | högst 300 frågor/dygn (taket 450 hårdkodat, källans gräns ~500) |

Med `poll_seconds: 60` blir det 11 frågor per minut till adsb.fi (≈ 16 000 per dygn), alla med 1 s mellanrum. En hämtning tar ~11–12 s.

`coverage.max_tiles_per_cycle` kan sättas till t.ex. 4 för att sprida frågorna (rundgång). Flygplan från rutor som inte hämtades i cykeln visas då i högst `stale_seconds` (300 s) men lagras som *exkluderade* (`stale_tile`) – de räknas aldrig i hexar, larm eller spoofing.

## AIS

Med `coverage.ais_follow: true` (standard) använder alla AIS-källor samma ruta:

- **aisstream.io** prenumererar på hela rutan (nyckel krävs, se [ais.md](ais.md)).
- **Digitraffic** (Finland) levererar fartyg i Östersjön; positioner utanför rutan filtreras bort.
- **Kystverket** (Norge, öppen NMEA-TCP) tas med när anslutningen når fram. Från testmaskinen den 30 november 2026 tog den tid (timeout), vilket visas i statusraden men inte stoppar övriga källor.

## Larm i stor skala

- Hex-larm (P1/P2) och spoofing gäller i hela rutan.
- Enskilda degraderade flygplan (P3) visas bara inom `coverage.p3_radius_km` (400 km) från hemmet, annars drunknar listan.
- Larmlistan begränsas till `coverage.max_alerts` (400).

## Databas, prestanda och lagringstid

Mätt live 30 november 2026, kväll (≈ 420 flygplan och 900–2 000 fartyg i rutan):

| Mått | Värde |
| --- | --- |
| ADS-B-hämtning, 11 rutor | ≈ 11–12 s |
| `/api/aircraft`, `/api/vessels`, `/api/hexes`, `/api/alerts` | 10–30 ms |
| Lagring per rad (inkl. index) | ≈ 230 byte |
| Tillväxt kväll | ≈ 0,4 MB per minut |

Vid dagstrafik (≈ 1 000–1 500 flygplan och 2 000–3 000 fartyg per minut) blir det uppskattningsvis 0,7–1 GB per dygn. Därför rensas rådata automatiskt:

```yaml
coverage:
  retention_hours: 24       # observationer och AIS-rader äldre än så tas bort (högst en gång i timmen)
  hex_retention_days: 30    # aggregerade H3-hexar (värmekarta, trender) sparas längre
```

Databasen blir då ungefär 1 GB i stationärt läge (SQLite återanvänder frigjort utrymme). Uppspelning (`Y`) når så långt tillbaka som `retention_hours`. Spoofinghändelser, lokaliseringar, NIC-baslinjen och dagsrapporterna är små och sparas.

## Stänga av

`coverage.enabled: false` återgår till den gamla enkla frågan runt `region` (250 NM runt Fotskäl), och `coverage.ais_follow: false` återgår till `ais.aisstream_bbox` och `ais.radius_nm`.

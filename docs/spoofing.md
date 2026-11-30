# Spoofing-detektion

Spoofing hålls **skilt från störning** (jamming), både i koden, i larmen och på kartan.

| | Störning (jamming) | Spoofing |
| --- | --- | --- |
| Vad händer i mottagaren | Tappar GNSS-lösningen | Får en falsk men trovärdig lösning |
| Typiskt i ADS-B | NIC/NACp sjunker | NIC är ofta *normal*, men spåret är orimligt |
| Hur STV ser det | NIC &lt; tröskel / baslinje, H3-hex | Spåranalys över de senaste 30 minuterna |
| Larmklass | `störning` | `spoofing` |
| Karta | Fyllda bärnstens/orange punkter och hexar | Rosa ringar och streckade hopplinjer (lager **P**) |

Kod: `src/storningsverket/spoof/detect.py` (rena funktioner) och `spoof/run.py` (körs efter varje ADS-B-hämtning). Händelser sparas i SQLite-tabellen `spoof_events`, unika per (ICAO, typ, tid).

## Kontroller

| Typ | Svensk etikett | Villkor (standardvärden i `config.yaml` → `spoofing`) | Prioritet |
| --- | --- | --- | --- |
| `jump` | Positionshopp | ≥ 30 km mellan två rapporter inom 300 s och beräknad fart &gt; 900 kt | P2 |
| `speed` | Omöjlig hastighet | Beräknad fart &gt; 900 kt (minst 10 s och 2 km mellan punkterna), eller rapporterad markfart &gt; 900 kt | P2 |
| `nic_ok_inconsistent` | NIC OK men inkonsekvent position | NIC ≥ 7, men farten mellan positionerna skiljer sig &gt; 250 kt från flygplanets egen rapporterade markfart (minst 30 s mellan punkterna) | P2 |
| `loop` | Cirkelmönster | Spåret vrider sig ≥ 720° inom 8 km radie (minst 6 punkter) | P3 |
| `cluster` | Gemensam falsk position | ≥ 4 luftburna flygplan (&gt; 1 500 ft) inom 1 km från varandra, med ≥ 8 000 ft höjdskillnad | P1 |

## Begränsningar

- Cirkelmönster kan vara ett helt vanligt väntemönster (holding). Därför bara P3.
- Gratiskällorna aggregerar flera mottagare. Ett enstaka hopp kan vara ett dataartefakt i flödet, inte spoofing. Korsvalideringen mellan adsb.fi och adsb.lol (se `confidence.md`) är till för just detta.
- Det här är indikationer i öppen data, inte en bekräftelse. Ingen radiohårdvara används och ingen signal mäts direkt.
- Litteratur om spoofing i ADS-B och varför hög NIC inte betyder "ingen störning": se `papers.md`, avsnitt 4.

# Störningsverket: konfidens 0–1

Formeln är **projektets egen** sammanvägning. Den kommer inte från Liu (2025), Schäfer (2023) eller GPSJAM. Den ger en enda siffra för *hur väl flera oberoende, svaga indicier pekar åt samma håll*, inte en sannolikhet i statistisk mening.

## Formel

\[
C = \mathrm{clip}_{[0,1]}\bigl(
0{,}25\,s + 0{,}25\,a + 0{,}20\,n + 0{,}15\,e + 0{,}15\,p
\bigr) \cdot k_x
\]

där \(k_x = 0{,}5 + 0{,}5\,x\) om korsvalidering finns för den aktuella hämtningen, annars \(k_x = 1\) (se nedan).

| Term | Symbol | Definition |
| --- | --- | --- |
| Urval | \(s\) | \(\mathrm{clip}(0{,}7\cdot n_\mathrm{deg}/20 + 0{,}3\cdot n_\mathrm{röd}/3 + 0{,}1\cdot n_\mathrm{gul}/6)\) |
| Metodöverensstämmelse | \(a\) | 1 om horisont- och NLS-lägen ligger ≤ 30 km isär; 0,5 om ≤ 80 km; 0,1 om längre; 0,35 om bara en metod gav svar; 0 om ingen |
| NOTAM | \(n\) | 1 om minst en GNSS-relaterad NOTAM korrelerar i tid/rum, annars 0 |
| EW-klass | \(e\) | den grova EW-konfidensen från `/api/ew` (redan takad) |
| Korsvalidering | \(x\) | andel degraderade luftfartyg som den andra källan (adsb.fi ↔ adsb.lol) också visar på samma plats och med samma NIC-bedömning; saknas om ingen jämförelse gjorts |
| Persistens | \(p\) | 0 vid tyst period ≥ 24 h; annars \(1 - t/24\) där \(t\) är timmar sedan senaste röda/gula hex (0 om \(t\ge 24\)) |

**Ytterligare tak:** om färre än tre degraderade luftfartyg, ingen röd hex och ingen NOTAM-träff begränsas \(C\) till 0,25. Syftet är att enstaka NIC-dippar inte ska se ut som en bekräftad händelse.

`GET /api/confidence` returnerar \(C\), deltermerna och formelsträngen. Siffran ska visas tillsammans med metod och begränsningar, inte som ett facit.

## NIC-baslinje (inlärd per transponder och typ)

Vilka luftfartyg som räknas som degraderade, och därmed termen \(s\), styrs av en **inlärd baslinje** i stället för en fast gräns.

- För varje ICAO-adress och varje typbeteckning (fältet `t`, t.ex. `A20N`) sparas ett histogram över rapporterad NIC (0–11) i SQLite-tabellen `nic_baseline`.
- Baslinjens *golv* är 25:e percentilen: den NIC som flygplanet når minst 75 % av tiden.
- Flaggning: \(\text{låg NIC} \iff \mathrm{NIC} < \min(7, \text{golv})\). Ett flygplan som alltid rapporterar NIC 6 flaggas alltså först under 6. Ett normalt flygplan (golv 8) flaggas fortfarande under 7.
- **Mognad:** ICAO-baslinjen används från 20 mätningar och typbaslinjen från 50 (`flagging.baseline_min_icao` / `baseline_min_type`). ICAO går före typ. Saknas mogen baslinje används den fasta gränsen NIC &lt; 7.
- **Ingen självinlärning av störning:** baslinjen uppdateras bara med mätningar i H3-celler som i samma hämtning är *gröna med tillräckligt många flygplan*. Röda/gula celler (pågående störning) och glesa celler (för få flygplan för att avgöra) lär inte in låg NIC som normalt. Ett ensamt lågt flygplan bland friska i en grön cell — det typiska fallet med dålig avionik — lärs däremot in.
- Varje observation får `nic_basis` (`icao`, `type` eller `fixed`) och `nic_floor`, synligt i måldata som NIC-BAS. `GET /api/baseline` visar hur många baslinjer som är mogna; `?key=<icao>` visar ett enskilt histogram.
- Stäng av med `flagging.baseline: false` för att gå tillbaka till enbart fast gräns.

## Korsvalidering mellan källor

Gratisaggregatorerna adsb.fi och adsb.lol tar emot data från delvis olika mottagarnät och bearbetar den var för sig. Om bara den ena visar låg NIC eller en hoppad position är det oftare ett fel i flödet än verklig störning.

- **Urval, inte varje hämtning.** Högst `crosscheck.max_per_day` (standard 300) extra anrop per UTC-dygn, jämnt utspridda (ett per 86 400 / 300 = 288 s). Den delade hastighetsbudgeten håller dessutom adsb.lol under 450 anrop/dygn totalt, eftersom adsb.lol också är reservkälla.
- **Par:** primär adsb.fi → jämförs med adsb.lol; primär adsb.lol → jämförs med adsb.fi; lokal readsb/airplanes.live → adsb.fi.
- **Överens** när positionerna ligger inom 5 km plus den sträcka flygplanet hinner med sin markfart under tidsskillnaden mellan hämtningarna, *och* båda källorna gör samma degraderad/inte degraderad-bedömning (samma NIC-baslinje).
- **Effekt:** varje observation får `xsrc` (1 överens, 0 oense, NULL ej jämförd) och en kort förklaring i `xsrc_note`. Enskilda P3-larm för oense luftfartyg döljs. Ett P1/P2-hexlarm sänks ett steg om färre än hälften av de jämförda degraderade luftfartygen i cellen bekräftas. Konfidensen multipliceras med \(k_x\) ovan: full bekräftelse ändrar inget, ingen bekräftelse halverar.
- `GET /api/crosscheck` visar de senaste jämförelserna. Statusraden visar `XS överens/jämförda`.

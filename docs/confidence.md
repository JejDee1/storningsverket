# Störningsverket: konfidens 0–1

Formeln är **projektets egen** sammanvägning. Den kommer inte från Liu (2025), Schäfer (2023) eller GPSJAM. Den ger en enda siffra för *hur väl flera oberoende, svaga indicier pekar åt samma håll*, inte en sannolikhet i statistisk mening.

## Formel

\[
C = \mathrm{clip}_{[0,1]}\bigl(
0{,}25\,s + 0{,}25\,a + 0{,}20\,n + 0{,}15\,e + 0{,}15\,p
\bigr)
\]

| Term | Symbol | Definition |
| --- | --- | --- |
| Urval | \(s\) | \(\mathrm{clip}(0{,}7\cdot n_\mathrm{deg}/20 + 0{,}3\cdot n_\mathrm{röd}/3 + 0{,}1\cdot n_\mathrm{gul}/6)\) |
| Metodöverensstämmelse | \(a\) | 1 om horisont- och NLS-lägen ligger ≤ 30 km isär; 0,5 om ≤ 80 km; 0,1 om längre; 0,35 om bara en metod gav svar; 0 om ingen |
| NOTAM | \(n\) | 1 om minst en GNSS-relaterad NOTAM korrelerar i tid/rum, annars 0 |
| EW-klass | \(e\) | den grova EW-konfidensen från `/api/ew` (redan takad) |
| Persistens | \(p\) | 0 vid tyst period ≥ 24 h; annars \(1 - t/24\) där \(t\) är timmar sedan senaste röda/gula hex (0 om \(t\ge 24\)) |

**Ytterligare tak:** om färre än tre degraderade luftfartyg, ingen röd hex och ingen NOTAM-träff begränsas \(C\) till 0,25. Syftet är att enstaka NIC-dippar inte ska se ut som en bekräftad händelse.

`GET /api/confidence` returnerar \(C\), deltermerna och formelsträngen. Siffran ska visas tillsammans med metod och begränsningar, inte som ett facit.

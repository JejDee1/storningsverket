# Störningsverket: NOTAM

Det finns **ingen** inkopplad officiell live-NOTAM-API i den här milstolpen.

- FAA:s NOTAM Management System / offentliga sökgränssnitt är inte ett självbetjänat, nyckelfritt API som vi kan polla obevakat. Vi anropar det inte.
- ICAO API och EUROCONTROL EAD kräver typiskt avtal/konto och är inte “gratis obevakat öppet data” i projektets mening.
- Tredjepartsaggregatorer (t.ex. inofficiella JSON-endpoints) används inte; villkor och fullständighet är inte verifierade som öppna källor.

**Källa:** operatören lägger ICAO-text (`.txt` / `.notam`) eller en enkel JSON-lista (`.json`) i `data/notam/`, eller pekar på en fil:

```powershell
.\.venv\Scripts\python.exe -m storningsverket import-notam data\notam
```

Parsern läser klassiska fält `Q)`, `A)`, `B)`, `C)`, `E)`, plockar lat/lon/radie ur Q-linjen (`5742N01224E025`) och flaggar GNSS-relaterade texter (GNSS, GPS, jamming, interference, spoofing, RFI, m.fl.).

Korrelation (`GET /api/notams`): tidsöverlapp mellan NOTAM och en röd/gul H3-bucka, och om båda har position ett avståndstest mot NOTAM-radien plus 30 km marginal. Det är ett *stödjande sammanträffande*, inte ett bevis för att NOTAM:en beskriver samma störare.

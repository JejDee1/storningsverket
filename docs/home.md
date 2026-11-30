# Hemposition – var den sparas och hur den ändras

Hempositionen (standard **Fotskäl**, 57,70° N 12,40° Ö) är mittpunkten för avståndsringar (i läge RING HEM), BRG/RNG, avstånd i larmlistan, radien för P3-larm och radien för Windows-notiser. Bevakningsområdet (`coverage.bbox`) ändras inte av hempositionen.

## Var config.yaml ligger

| Hur STV körs | Fil |
| --- | --- |
| Installerat program (Setup-exe) eller portabel zip på Windows | `%LOCALAPPDATA%\Storningsverket\config.yaml`, normalt `C:\Users\<namn>\AppData\Local\Storningsverket\config.yaml` |
| Om miljövariabeln `STV_USER_ROOT` är satt | `%STV_USER_ROOT%\config.yaml` |
| Från källkod (`stv serve`) | `STV_CONFIG` om den är satt, annars `config.yaml` i arbetskatalogen |

Programmet skapar filen vid första starten som en kopia av `config.example.yaml`. Uppgraderingar skriver aldrig över den. Klistra in `%LOCALAPPDATA%\Storningsverket` i Utforskarens adressfält för att öppna mappen. Rutan SÄTT HEM visar också den fullständiga sökvägen.

## Ändra i programmet (rekommenderas) – ingen omstart

1. Öppna **SÄTT HEM** på ett av tre sätt:
   - knappen i **REGLAGE** (`B`) under ZOOM,
   - tangenten **Shift+H**,
   - **högerklick** på kartan, eller **långt tryck** på pekskärm → **SÄTT HEM HÄR**. Koordinaterna fylls då i från den punkten. Det fungerar i C2, RUTNÄT och DELAD.
2. Skriv ett namn och latitud/longitud i decimalgrader, t.ex. `59.33` och `18.07`. Punkt eller komma fungerar. **KARTANS MITT** fyller i kartans mittpunkt.
3. Tryck **SPARA** eller Enter.

Den nya positionen gäller direkt för ringar, BRG/RNG, larmavstånd, P3-radien och notiserna. Den skrivs också till `config.yaml`, så den finns kvar vid nästa start. Bara blocket `home:` skrivs om; kommentarer och alla andra inställningar lämnas orörda. Om den gamla enkla ADS-B-frågan (`region`, används när `coverage.enabled: false`) låg på det gamla hemmet flyttas den med.

**HEM: FOTSKÄL (STANDARD)** i REGLAGE, eller **ÅTERSTÄLL: FOTSKÄL** i rutan, går tillbaka till Fotskäl.

## Ändra för hand

Stäng STV (stäng programmets konsolfönster), öppna `config.yaml` i Anteckningar och ändra:

```yaml
home:
  name: "Fotskäl"
  lat: 57.70
  lon: 12.40
```

Spara och starta STV igen. En ändring för hand kräver **omstart**, eftersom filen bara läses vid start.

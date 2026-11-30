# Windows-notiser för P1-larm

STV kan visa en vanlig Windows-notis (toast) när ett **P1-larm** inträffar inom en vald radie runt hempositionen (standard Fotskäl, 57,70° N 12,40° E). Du behöver inte ha instrumentpanelen öppen; det räcker att STV körs.

- **Gratis och lokalt.** Notisen visas via Windows PowerShell 5.1, som finns i alla Windows 10/11, och Windows egna notissystem. Ingen molntjänst, inget konto, inget extra program.
- **Linux/macOS:** ingenting händer (tyst no-op).
- **Vad som räknas:** P1 från störning (röd H3-cell) och, om `include_spoofing` är på, P1 från spoofing (flera flygplan på samma falska position). Avståndet räknas från `home` till larmets position.
- **Inget tjat:** samma cell eller samma flygplan och spoofingtyp aviseras högst en gång per `cooldown_minutes` (30). Det lagras i SQLite-tabellen `notifications_sent`, så en omstart ger inte dubbletter. Högst `max_per_run` (3) notiser per hämtning.

## Inställningar (`config.yaml`)

```yaml
notifications:
  enabled: true
  radius_km: 100        # t.ex. 50 för bara närområdet
  min_priority: P1      # P2 ger även gula celler
  include_spoofing: true
  cooldown_minutes: 30
  max_per_run: 3
  backend: auto         # auto = PowerShell-notis, plyer = om du installerat plyer, none = av
```

Den installerade versionen läser `%LOCALAPPDATA%\Storningsverket\config.yaml`.

## Testa

```powershell
stv notify-test
```

eller i den installerade versionen: `StorningsverketPejl.exe notify-test` i installationsmappen. Syns ingen notis: kontrollera *Inställningar → System → Meddelanden* och att *Fokushjälp/Stör ej* är avstängt. Notisen visas under namnet *Windows PowerShell*.

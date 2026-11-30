# Windows-installation — Störningsverket – Pejl m/26

## Ladda ner (rekommenderat)

Du behöver **inte** Python eller Inno Setup på datorn i Fotskäl. Hämta en färdig build från [senaste utgåvan](https://github.com/JejDee1/storningsverket/releases/latest):

1. Ladda ner **StorningsverketPejl-Setup-0.3.1.exe**.
2. Dubbelklicka. Om SmartScreen varnar: *Mer information* och sedan *Kör ändå* (filen är osignerad, se nedan).
3. Installera för din användare — administratörslösenord behövs inte.
4. Starta **Störningsverket – Pejl m/26**. Instrumentpanelen öppnas på [http://127.0.0.1:8000](http://127.0.0.1:8000).
5. Konfiguration, SQLite och loggar: `%LOCALAPPDATA%\Storningsverket`.

Portabelt alternativ: **StorningsverketPejl-portable-0.3.1.zip**. Packa upp hela mappen och kör `StorningsverketPejl.exe`.

Resten av det här dokumentet beskriver hur *utvecklare* bygger installern själva, antingen på Windows eller med Wine på Linux.

Allt körs lokalt på din Windows-dator. Ingen molntjänst, ingen hårdvara och inga betal-API:er krävs. Det här dokumentet beskriver hur du bygger en installerbar `.exe`, vad som följer med, och var filerna hamnar efter installationen.

Målet är en **per-användare-installation** som inte kräver administratörsrättigheter. Startmenyn får en genväg, skrivbordsgenväg är valfri, och avinstallationsprogrammet följer med.

## Vad installationen innehåller

Installationspaketet är fristående. Efter installationen behövs ingen separat Python-installation för att *köra* programmet (Python behövs bara när du *bygger* paketet).

Ingår:

- **Python-runtime** som PyInstaller packar in, tillsammans med projektets beroenden från `pyproject.toml`:
  - `httpx` — HTTP-klient mot de fria ADS-B-källorna
  - `h3` — hexagonrutor för aggregering
  - `fastapi` — API och instrumentpanelens backend
  - `uvicorn[standard]` — lokal webbserver
  - `pyyaml` — läsning av `config.yaml`
- **Statisk instrumentpanel** (HTML, CSS, JavaScript och typsnittet IBM Plex Mono) som öppnas på `http://127.0.0.1:8000`.
- **Standardkonfiguration** kopierad från `config.example.yaml` vid första körningen:
  - primär ADS-B-källa: **adsb.fi** (öppen data, ingen nyckel)
  - reserver: **adsb.lol** och **airplanes.live**
  - pejlplats Fotskäl (`57.70 N, 12.40 E`), zoomnivåerna 5/20/50/100/200 km
- **Launcher** (`StorningsverketPejl.exe`) som startar servern och öppnar instrumentpanelen i standardwebbläsaren.

Ingår **inte**:

- Ingen radiomottagare, ingen RTL-SDR och ingen annan hårdvara.
- Inga betal-API:er, inga molnkonton och inga prenumerationer.
- Flightradar24 används inte.
- Installern och `.exe`-filen är **osignerade** (se [SmartScreen](#osignerad-exe-och-smartscreen) nedan).

Konfiguration, SQLite-databas och loggar skrivs *inte* i programkatalogen. De läggs i en skrivbar katalog per användare, så att uppgraderingar inte skriver över dina inställningar eller historik.

## Förutsättningar för att bygga

På datorn som *bygger* paketet behövs:

1. **Python 3.11 eller senare** för Windows, med alternativet "Add python.exe to PATH" ikryssat.
   - Nedladdning: <https://www.python.org/downloads/windows/>
   - Den officiella `py`-launcher (t.ex. `py -3.11`) fungerar också.
2. **Git**, för att hämta källkoden från [JejDee1/storningsverket](https://github.com/JejDee1/storningsverket).
3. **Inno Setup 6** (valfritt men krävs för *installationsprogrammet* `StorningsverketPejl-Setup-<version>.exe`). Utan Inno Setup får du ändå den körbara onedir-mappen, som kan startas direkt.
   - Nedladdning (gratis): <https://jrsoftware.org/isdl.php>
   - Standardinstallationen räcker; skriptet letar efter `ISCC.exe` under `C:\Program Files (x86)\Inno Setup 6\`, `C:\Program Files\Inno Setup 6\`, `%LOCALAPPDATA%\Programs\Inno Setup 6\` och på `PATH`.

Bygget använder bara gratisverktyg: Python, pip, PyInstaller och Inno Setup.

## Så här bygger du

Öppna PowerShell i en klon av repot och kör:

```powershell
git clone https://github.com/JejDee1/storningsverket.git
cd storningsverket
.\scripts\build-exe.ps1
```

Skriptet gör följande:

1. Skapar (vid behov) en virtuell miljö i `.venv`.
2. Installerar paketet med beroenden (`pip install -e .`) och PyInstaller 6 eller senare.
3. Bygger en **onedir**-app enligt `packaging/storningsverket.spec`. Startpunkten är `packaging/launcher.py`.
4. Om Inno Setup 6 finns installerat kompileras `packaging/installer.iss` till en Setup-`.exe`.

Det går bra att köra skriptet om och om igen. Tidigare utdata i `dist\StorningsverketPejl` skrivs över.

## Var utdata hamnar

Efter ett lyckat bygge, i repots rot:

| Fil eller katalog | Innehåll |
| --- | --- |
| `dist\StorningsverketPejl\StorningsverketPejl.exe` | Själva programmet (onedir; katalogen `_internal` måste följa med) |
| `dist\StorningsverketPejl\_internal\` | Inbakad runtime, beroenden och statiska filer |
| `dist\StorningsverketPejl-Setup-0.3.1.exe` | Installationsprogram (finns bara om Inno Setup kördes; versionsnumret följer `pyproject.toml`) |

Onedir-mappen är körbar som den är: dubbelklicka på `StorningsverketPejl.exe`. Flytta i så fall **hela** mappen `StorningsverketPejl`, inte bara `.exe`-filen.

Installationsprogrammet är det du ger till datorn i Fotskäl om du vill ha Start-meny, valfri skrivbordsgenväg och avinstallationsstöd.

## Installera

1. Kör `dist\StorningsverketPejl-Setup-0.3.1.exe` (versionsnumret kan vara högre).
2. Windows SmartScreen kan varna eftersom filen är osignerad. Välj *Mer information* och sedan *Kör ändå* om du litar på bygget (se nedan).
3. Guiden installerar som standard i `%LOCALAPPDATA%\Programs\Storningsverket`, alltså under din egen användarprofil. Administratörslösenord behövs inte.
4. En genväg skapas i Start-menyn. Skrivbordsgenväg skapas bara om du kryssar för det.
5. Efter installationen kan du starta programmet direkt från guiden, eller via genvägen **Störningsverket – Pejl m/26**.

Programmet startar den lokala servern och öppnar `http://127.0.0.1:8000` i standardwebbläsaren. Ett konsolfönster visas med loggen. Stoppa med Ctrl+C eller genom att stänga fönstret.

Port och bindningsadress styrs av `config.yaml` (standard `127.0.0.1:8000`).

## Avinstallera

Använd *Appar > Installerade appar* i Windows-inställningar, eller *Lägg till eller ta bort program*, och välj **Störningsverket – Pejl m/26**. Avinstalleraren tar bort programfilerna och genvägarna.

**Konfiguration, databas och loggar lämnas kvar** med flit, så att historik inte försvinner vid en ominstallation. Ta bort dem manuellt om du vill rensa allt:

```text
%LOCALAPPDATA%\Storningsverket
```

I Utforskaren kan du klistra in den sökvägen i adressfältet.

## Var konfiguration, data och loggar ligger

Programkatalogen (under `%LOCALAPPDATA%\Programs\Storningsverket`) behandlas som skrivskyddad. Vid första körningen skapas en skrivbar katalog:

```text
%LOCALAPPDATA%\Storningsverket\
    config.yaml      ← kopia av config.example.yaml första gången; ändras inte vid senare starter
    data\
        stv.sqlite   ← observationshistorik
        stv.pid      ← process-id medan servern körs
    logs\
        storningsverket.log
```

Befintlig `config.yaml` skrivs aldrig över av en uppgradering eller en ny start. Redigera den filen för att byta port eller källor (kräver omstart). Pejlplatsen (din plats, `home:` i filen) ändras enklast i programmet med **ANGE PEJLPLATS** (Shift+H, REGLAGE eller högerklick på kartan → Ange pejlplats här) – den sparas i samma fil och gäller direkt. Se [home.md](home.md).

Miljövariabler som launchern sätter (du behöver normalt inte röra dem):

- `STV_CONFIG` — full sökväg till `config.yaml`
- `STV_DATA_DIR` — `data`-katalogen ovan
- `STV_USER_ROOT` — valfri överskrivning av hela användarkatalogen (används av tester)
- `STV_NO_BROWSER=1` — starta servern utan att öppna webbläsaren

## Brandvägg

Standardbindningen är **endast localhost** (`127.0.0.1`). Windows-brandväggen ska i normala fall inte fråga, och tjänsten är inte nåbar från andra datorer i nätverket.

Om du ändrar `host` i `config.yaml` till `0.0.0.0` blir tjänsten nåbar utifrån och Windows kan då visa en brandväggsdialog. Låt inställningen vara `127.0.0.1` om du inte medvetet vill dela instrumentpanelen på det lokala nätet.

## Osignerad .exe och SmartScreen

Varken `StorningsverketPejl.exe` eller Setup-filen är digitalt signerad. Ett kodsigneringscertifikat är en betaltjänst och används därför inte. Windows SmartScreen och vissa antivirusprogram kan visa:

> Windows skyddade din dator

eller en liknande varning. Det betyder inte att filen är modifierad, bara att Microsoft inte känner igen utgivaren. Om du själv har byggt paketet från det här repot: klicka på **Mer information** och **Kör ändå**.

Vill du bli av med varningen på sikt behöver du ett eget Authenticode-certifikat och signera utdata efter bygget. Det ingår inte i det fria bygget.

## Felsökning

**"Python is not found" / skriptet avbryts redan i början.**  
Installera Python 3.11+ och kryssa för "Add python.exe to PATH". Öppna en *ny* PowerShell och kör `py -3 --version` eller `python --version`.

**PyInstaller misslyckas.**  
Läs felutskriften. Vanliga orsaker är en för gammal Python, ett avbrutet `pip install`, eller att antivirus låser filer under `build\` och `dist\`. Stäng programmet om det redan körs, och kör skriptet igen.

**Inno Setup hittas inte.**  
Onedir-appen i `dist\StorningsverketPejl\` är ändå klar. Installera Inno Setup 6 och kör `.\scripts\build-exe.ps1` igen för att få Setup-`.exe`.

**Port 8000 är upptagen.**  
Ändra `port:` i `%LOCALAPPDATA%\Storningsverket\config.yaml` och starta om. Kontrollera också att inte en tidigare instans fortfarande körs (konsolfönster eller `stv.pid`).

**Webbläsaren öppnas men instrumentpanelen är tom / 404.**  
Hela onedir-mappen måste finnas kvar, särskilt `_internal\storningsverket\static\`. Kopiera inte bara `.exe`-filen. Bygg om om den katalogen saknas.

**Inga flygplan syns.**  
Programmet hämtar data från internet. Kontrollera att datorn kommer åt `https://opendata.adsb.fi`. `adsb.lol` är reserv (begränsat antal anrop per dygn). `airplanes.live` kan svara 403 tills projektet är registrerat hos dem. Fel syns i konsolen och i `logs\storningsverket.log`.

**Programmet startar inte efter installation.**  
Kör `StorningsverketPejl.exe` från programkatalogen i en PowerShell för att se felmeddelandet. Kontrollera loggfilen ovan.

**Bygget på Linux ger inte en Windows-`.exe`.**  
PyInstaller korskompilerar inte. Windows-installern måste byggas på en Windows-dator (eller i GitHub Actions med `windows-latest`). En Linux-byggnad av samma `.spec` kan användas för att *verifiera* att launchern startar och att instrumentpanelen svarar, men den binären går inte att installera på Windows.

## CI-mall för senare

Filen [`docs/github-actions-windows-build.yml`](github-actions-windows-build.yml) är en färdig arbetsflödesmall. Lägg den som `.github/workflows/windows-build.yml` när GitHub-tokenet har `workflow`-behörighet. Mallen bygger på `windows-latest`, installerar Inno Setup via Chocolatey och laddar upp Setup-`.exe` som artefakt.


## Bygga på Linux med Wine

Utvecklare utan en Windows-dator kan bygga samma officiella Windows-Python + Inno Setup-kedja under Wine 10 (gratis):

```bash
# Förutsättningar: wine, wine64, wine32:i386, curl, zip (Debian/Ubuntu).
./scripts/build-exe-wine.sh
```

Skriptet installerar tyst officiell Windows Python 3.12 och Inno Setup 6 i ett eget Wine-prefix och skriver:

- `dist/StorningsverketPejl/StorningsverketPejl.exe` (onedir)
- `dist/StorningsverketPejl-Setup-<version>.exe`
- `dist/StorningsverketPejl-portable-<version>.zip`

Detta är *inte* något slutanvändaren behöver köra.

## Relaterade filer i repot

- `scripts/build-exe.ps1` — byggscriptet för Windows (kräver Python och ev. Inno Setup på byggdatorn)
- `scripts/build-exe-wine.sh` — samma Windows-binärer, byggda under Wine på Linux
- `packaging/launcher.py` — startpunkt som förbereder användarkatalog, startar servern och öppnar webbläsaren
- `packaging/storningsverket.spec` — PyInstaller-specifikation (onedir)
- `packaging/installer.iss` — Inno Setup-skript (per användare, ingen admin)
- `packaging/icon.ico` — programikonen (16–256 px) för exe-filen, installationsprogrammet och genvägarna; byggs från Joels logotypöversikt `packaging/logo-overview.png` med `python scripts/make_brand.py`, som också skriver installationsprogrammets bilder (`packaging/installer/`), favikonen och logotyperna i instrumentpanelen; se [brand.md](brand.md)
- `config.example.yaml` — förlagan som kopieras vid första körningen

## Nytt i 0.3.1

- **Genvägen på skrivbordet visade en mapp.** Genvägens namn innehöll ”Pejl m/26”, och Windows tolkar ”/” som mappavskiljare. Installationsprogrammet skapade därför en *mapp* ”Störningsverket – Pejl m” med en genväg ”26” i, både på skrivbordet och i Start-menyn. Från 0.3.1 heter genvägen **Störningsverket – Pejl m-26**, pekar på `StorningsverketPejl.exe` och har programikonen. Installationsprogrammet tar bort den gamla mappen (om den bara innehåller den gamla genvägen) och ber Utforskaren uppdatera ikonerna. Syns ändå en gammal ikon: ta bort den för hand och logga ut och in igen.
- **REGLAGE, hjälprutan och trendpanelen hamnade bakom kartan i RUTNÄT och DELAD.** Kartorna är nu egna staplingslager, så inget i kartan kan lägga sig över paneler och dialoger. Tidslinjen för uppspelning syns nu i alla vyer.
- **ANGE PEJLPLATS** i programmet: Shift+H, knapp i REGLAGE, högerklick eller långt tryck på kartan. Gäller direkt och sparas i `config.yaml`. Se [home.md](home.md).

## Nytt i 0.3.0

- **Hela Östersjöregionen** bevakas (53–71,5° N, 4–32° Ö). Fotskäl är fortfarande hem. Inställningarna ligger i blocket `coverage:` – en befintlig `config.yaml` behöver inte ändras, standardvärdena gäller. Se [coverage.md](coverage.md).
- **Databasen** rensas nu automatiskt: rådata äldre än 24 h (`coverage.retention_hours`) tas bort en gång i timmen, hexar efter 30 dygn. Räkna med upp till ungefär 1 GB i `%LOCALAPPDATA%\Storningsverket\data`.
- **Infokort** när muspekaren hålls över flygplan och fartyg (även i RUTNÄT), nya flygplanssymboler, ringcentrum HEM/KARTA (`C`), zoom 500 km (`6`) och REGION (`7`).
- **Ny ikon och logotyp** (genvägar, installationsprogram, topplist). Windows kan visa den gamla ikonen tills ikoncachen uppdateras (logga ut och in igen).
- aisstream.io-nyckeln ingår fortfarande inte; den läses från `AISSTREAM_API_KEY` eller din lokala `config.yaml` som tidigare.

## Nytt i 0.2.1

- **REGLAGE:** knappen `REGLAGE` i topplisten (eller tangenten `B`) öppnar en flyttbar knappanel med alla tangentbordsfunktioner, för mus eller pekskärm. Uppgradera genom att köra den nya installationsfilen; inställningar och databas behålls.

## Nytt i 0.2.0

- **aisstream.io-nyckeln ingår inte** i installationsfilen eller zip-filen. Lägg in din egen gratisnyckel på datorn — enklast som användarmiljövariabel i PowerShell:

  ```powershell
  [Environment]::SetEnvironmentVariable("AISSTREAM_API_KEY", "din-nyckel-här", "User")
  ```

  Starta sedan om STV. Alternativt `ais: aisstream_key: "…"` i `%LOCALAPPDATA%\Storningsverket\config.yaml`. Se [ais.md](ais.md).
- **Uppgradering:** en befintlig `config.yaml` skrivs inte över. Nya inställningar (`spoofing`, `crosscheck`, `notifications`, `reports`, `flagging.baseline*`) har standardvärden i koden; kopiera blocken från `config.example.yaml` i installationsmappen om du vill ändra dem. Databasen uppgraderas automatiskt (nya kolumner och tabeller läggs till).
- **Kommandon via exe-filen** (i en PowerShell i installationsmappen):

  ```powershell
  .\StorningsverketPejl.exe notify-test           # visa en testnotis
  .\StorningsverketPejl.exe report                # skriv gårdagens dagsrapport
  .\StorningsverketPejl.exe report --date 2026-11-29
  ```

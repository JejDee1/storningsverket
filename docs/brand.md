# Varumärke – Störningsverket PEJL m/26

![Liggande logotyp, mörk](brand/lockup-horizontal-dark.png)

Källa: Joels logotypöversikt `packaging/logo-overview.png` (utgåva 1, 2026-11-30). Alla filer nedan är beskurna ur den med `python scripts/make_brand.py` – bara skalning (Lanczos), aldrig sträckning, och inga etiketter från översikten.

## Varianter och var de används

Från v0.3.1 använder programmet **bara den svartvita mörka logotypen**: Joels svarta emblem och ordbilden ”Störningsverket PEJL m/26” i vitt på nästan svart (`#0E0E0E`), utan färg. Källa: `packaging/logo-source.png` (samma emblem som den svarta ikonen `packaging/icon-source.png`). `python scripts/make_mono_logo.py` ritar om den som **vektor** (potrace) till `packaging/brand/*.svg`; `python scripts/make_brand.py` renderar sedan varje bild direkt ur vektorn i exakt rätt pixelstorlek (rsvg-convert) – ingen uppskalning, skarpa kanter. Den vita ordbilden på grått, den färgade navy-varianten och den ljusa varianten används inte längre i programmet.

| Variant | Fil | Används i | Storlek |
| --- | --- | --- | --- |
| Liggande, svartvit (vektor) | `packaging/brand/logo-dark.svg` → `static/brand/logo-dark.svg` | Topplisten (alla vyer), RUTNÄT-/DELAD-panelens rubrik, hjälprutans rubrik | SVG: 121 × 32 px i topplisten och panelen, 152 × 40 px i hjälprutan – skarp i 100 %, 200 % och 300 % |
| Liggande, svartvit (PNG ur vektorn) | `static/brand/logo-dark-{32,40,56}-{1,2,3}x.png`, `docs/brand/lockup-horizontal-dark.png` | Reserv / README | 1×, 2×, 3× av varje CSS-höjd; proportion 836 : 221 |
| Staplad, svartvit | `packaging/brand/logo-dark-stacked.svg` → `docs/brand/lockup-stacked-dark.png` | Installationsprogrammets vänsterpanel (`packaging/installer/wizard-*.png`, 164 × 314 till 410 × 797 = 100–250 % DPI) | renderad i varje storlek, 86 % av panelbredden |
| Emblem, svartvitt på svart ruta | `packaging/brand/emblem-dark.svg` → `docs/brand/installer-small.png` | Installationsprogrammets övre högra hörn (`packaging/installer/small-*.png`, 55 × 55 till 138 × 140) | renderad i varje storlek |
| Symbol i färg | `docs/brand/symbol.png` | Favikon (webbläsarflik) | |
| Appikon (navy rundad kvadrat) | `packaging/icon.ico`, `docs/brand/app-icon-256.png` | Exe-filen, genvägar, installations- och avinstallationsikon | |
| Liten skala (förenklad symbol) | 16 och 32 px i `icon.ico` och `favicon.ico` | Aktivitetsfält, filutforskare, flikar | |

Vektorn är spårad ur en 278 px hög bild; vid mycket stor förstoring (> 5×) syns att källan var en rasterbild. En ursprunglig vektorfil från Joel skulle ge det sista i skärpa – lägg den i `packaging/brand/` med samma namn.

Dagsrapporten är text/JSON/CSV och har ingen grafisk logga.

Ikonen innehåller 16, 24, 32, 48, 64, 128 och 256 px. 48 px och uppåt är navy-rutan (ritad skarpt i varje storlek) med färgsymbolen; 16–32 px är den förenklade symbolen från översiktens rad *Liten skala*.

## Färger

| Namn | Hex | Användning |
| --- | --- | --- |
| Blå | `#0069B4` | Symbolens fält; tunn accentlinje under topplisten |
| Navy | `#0B1F3A` | Appikon, mörka lockups, installationsprogrammets panel |
| Gul | `#FFD000` | Symbolens figur |
| Orange | `#E8731C` | Signalstreck i symbolen |

Instrumentpanelen behåller sin radarpalett (kol, grönt, cyan, bärnsten) och sitt enda typsnitt (IBM Plex Mono). Topplisten använder den svartvita logotypen i en liten nästan svart ruta. Logotypens blå och gula används bara som liten accent – favikonen och en tunn blå linje – och det finns inget ljust läge.

## Typsnitt

- **Barlow ExtraBold Italic** – ordbilden ”Störningsverket”
- **Barlow Condensed SemiBold** – ”PEJL m/26”

Barlow är licensierat under **SIL Open Font License 1.1** (fritt att använda, bädda in och distribuera, även kommersiellt; får inte säljas fristående). I logotypen är texten konverterad till kurvor, så inga typsnittsfiler behövs i programmet och inga följer med.

## Regler

- Ändra inte proportioner, färger eller avstånd i symbolen och ordbilden.
- Ha luft runt logotypen – minst symbolens halva bredd.
- Använd bara den svartvita mörka logotypen. Behöver den stå på ljus bakgrund: lägg den mörka rutan som den är.
- Under 48 px: använd den förenklade symbolen.
- Ingen officiell Försvarsmaktssymbolik ingår eller ska läggas till.

## Tidigare varianter

`packaging/icon-source.png` (svart rundad kvadrat med vit symbol) var den första ikonfilen från Joel. Den ersätts av översikten men ligger kvar som reserv; `scripts/make_icon.py` kan fortfarande bygga ikonen ur den. `packaging/logo-source.png` (vit ordbild på mörkgrått) är källan till den svartvita logotypen (spåras till vektor av `make_mono_logo.py`).

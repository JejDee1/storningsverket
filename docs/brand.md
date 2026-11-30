# Varumärke – Störningsverket PEJL m/26

![Liggande logotyp, mörk](brand/lockup-horizontal-dark.png)

Källa: Joels logotypöversikt `packaging/logo-overview.png` (utgåva 1, 2026-11-30). Alla filer nedan är beskurna ur den med `python scripts/make_brand.py` – bara skalning (Lanczos), aldrig sträckning, och inga etiketter från översikten.

## Varianter och var de används

| Variant | Fil | Används i |
| --- | --- | --- |
| Liggande, mörk (navy) | `docs/brand/lockup-horizontal-dark.png`, `static/brand/lockup-horizontal-dark.png` | README-rubrik, hjälprutans rubrik i instrumentpanelen |
| Liggande, ljus (med underrubrik) | `docs/brand/lockup-horizontal-light.png` | Dokument på ljus bakgrund |
| Staplad, mörk | `docs/brand/lockup-stacked-dark.png` | Installationsprogrammets vänsterpanel (`packaging/installer/wizard-*.png`) |
| Vit ordbild, monokrom (symbol + ”Störningsverket PEJL m/26”) | `packaging/logo-source.png` → `docs/brand/wordmark-white.png`, `static/brand/wordmark-white-1x.png` / `-2x.png` | Instrumentpanelens topplist, vänster (32 px hög, 2× för hög DPI). Ersätter där både symbol och textrubrik. |
| Symbol i färg (rund, genomskinlig bakgrund) | `docs/brand/symbol.png`, `static/brand/symbol-96.png` | Favikon, installationsprogrammets övre högra hörn (`packaging/installer/small-*.png`) |
| Appikon (navy rundad kvadrat) | `packaging/icon.ico`, `docs/brand/app-icon-256.png` | Exe-filen, genvägar, installations- och avinstallationsikon |
| Liten skala (förenklad symbol) | 16 och 32 px i `icon.ico` och `favicon.ico` | Aktivitetsfält, filutforskare, flikar – läser bättre än den fulla symbolen |

Ikonen innehåller 16, 24, 32, 48, 64, 128 och 256 px. 48 px och uppåt är navy-rutan (ritad skarpt i varje storlek) med färgsymbolen; 16–32 px är den förenklade symbolen från översiktens rad *Liten skala*.

## Färger

| Namn | Hex | Användning |
| --- | --- | --- |
| Blå | `#0069B4` | Symbolens fält; tunn accentlinje under topplisten |
| Navy | `#0B1F3A` | Appikon, mörka lockups, installationsprogrammets panel |
| Gul | `#FFD000` | Symbolens figur |
| Orange | `#E8731C` | Underrubrikslinje (ljus lockup), signalstreck i symbolen |
| Gräddvit | `#F4F1E8` | Bakgrund för ljusa varianter |

Instrumentpanelen behåller sin radarpalett (kol, grönt, cyan, bärnsten) och sitt enda typsnitt (IBM Plex Mono). Topplisten använder den vita monokroma ordbilden, så att den smälter in i radarytan. Logotypens blå och gula används bara som liten accent – favikonen, hjälprutans logotyp och en tunn blå linje – och det finns inget ljust läge.

## Typsnitt

- **Barlow ExtraBold Italic** – ordbilden ”Störningsverket”
- **Barlow Condensed SemiBold** – ”PEJL m/26”

Barlow är licensierat under **SIL Open Font License 1.1** (fritt att använda, bädda in och distribuera, även kommersiellt; får inte säljas fristående). I logotypen är texten konverterad till kurvor, så inga typsnittsfiler behövs i programmet och inga följer med.

## Regler

- Ändra inte proportioner, färger eller avstånd i symbolen och ordbilden.
- Ha luft runt logotypen – minst symbolens halva bredd.
- Använd navy-varianterna på mörk bakgrund och den ljusa på ljus bakgrund.
- Under 48 px: använd den förenklade symbolen.
- Ingen officiell Försvarsmaktssymbolik ingår eller ska läggas till.

## Tidigare varianter

`packaging/icon-source.png` (svart rundad kvadrat med vit symbol) var den första ikonfilen från Joel. Den ersätts av översikten men ligger kvar som reserv; `scripts/make_icon.py` kan fortfarande bygga ikonen ur den. `packaging/logo-source.png` (vit ordbild på mörkgrått) används för topplisten: `make_brand.py` gör den grå bakgrunden genomskinlig (alfa ur ljusheten) och beskär till motivet.

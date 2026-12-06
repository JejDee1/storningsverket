# Visuell stil — C2-/radaryta

Dashboarden är en civil, mörk lägesbild inspirerad av *allmänna* nattoperatörskonsoler, inte en kopia av ett officiellt Försvarsmaktssystem. Inga kronor, heraldiska vapen, förbandstecken eller officiella logotyper används. Färg- och typval är våra egna. Bakgrunden till de *interaktionsprinciper* som motiverar layouten finns i [forsvarsmakten-ui.md](forsvarsmakten-ui.md).

**Endast mörkt läge.** Det finns ingen ljustema-växling.

## Palett

| Token | Hex | Användning |
| --- | --- | --- |
| `--bg` | `#070908` | Sid- och kartbakgrund, nästan svart kol |
| `--bg-elev` | `#0C100E` | Topplist och statusrad |
| `--panel` | `#101411` | Sidopaneler (larm, måldata) |
| `--panel-edge` | `#1A2620` | Panelkanter |
| `--line` | `#1E3A28` | Inre avdelare |
| `--grid` | `rgba(80, 200, 140, 0.16)` | Tunt rutnät över kartan |
| `--cyan` | `#3DFFC8` | Primär accent, svepline, pejlplats, rubriker |
| `--green` | `#7CFF6B` | Friska luftfartyg, feed OK |
| `--green-dim` | `#2A6B3A` | Grön hex-kontur |
| `--amber` | `#F5A623` | P2, varning, räknare |
| `--orange` | `#FF7A18` | Degraderade mål, röd hex (störning) |
| `--p1` | `#FF8A3D` | P1-larm, vänsterkant (utan blink) |
| `--p3` | `#7A8F70` | P3, nedtonat |
| `--text` | `#D4E8D6` | Primär text |
| `--text-dim` | `#6A8A72` | Etiketter, klockprefix |
| `--danger` | `#E85D4C` | Feedfel |

Kartstil: egen MapLibre-stil mot OpenFreeMap vektorkakor (`https://tiles.openfreemap.org/planet`), omfärgad till kolgrön natt — inte en ljus OSM-karta och inte officiell militär geodata.

## Typografi

- **Ett enda typsnitt:** IBM Plex Mono (SIL Open Font License), självhostat som `static/fonts/*.woff`. Ingen Google Fonts-laddning, ingen andra typfamilj i UI eller kartetiketter (`font-display: block` så att typen inte “hoppar”).
- Tabular numerals överallt: `font-variant-numeric: tabular-nums` och `font-feature-settings: "tnum" 1` på `html` och alla avläsningar (klocka, statusrad, koordinater, MGRS, bäring, avstånd, larmmeta).
- Vikt 400 löptext, 600 rubriker och anropssignal.
- Antialiasing: `-webkit-font-smoothing: antialiased`, `-moz-osx-font-smoothing: grayscale`, `text-rendering: geometricPrecision`, MapLibre `antialias: true`, svepline-canvas i devicePixelRatio med `imageSmoothingEnabled`.
- **En gemensam tick** (100 ms / 10 Hz) målar alla avläsningar (UTC, lokal tid, pekarkoordinater, statusrad). DOM skrivs bara när texten faktiskt ändrats, så siffror inte flimrar. Datapoll (8 s) uppdaterar state; larmlistan byggs om bara när innehållet ändrats.

## Komponenter

- **Top-HUD:** systemsignal till vänster, UTC + europeisk/Stockholm-lokal tid till höger.
- **Larmlista:** prioritet P1/P2/P3, vänsterkant i prioritetens färg, ingen blink eller strobe. P1 tar starkare kontrast och tjockare kant.
- **Kartyta:** mörk bas, avståndsringar runt pejlplatsen, ev. svepline, tunt kors i bildcentrum.
- **Måldata-panel:** nyckel/värde i monovidd, MGRS, bäring och avstånd från hem.
- **Statusrad (alltid synlig):** feedhälsa, senaste uppdatering, antal luftfartyg, degraderade, larm, aktiva lager.
- **Hörnavläsningar:** pekarens lat/lon + MGRS (nedre vänster); hem, bäring, avstånd (nedre höger).
- **REGLAGE (knappanel):** knappen `REGLAGE` står mellan vyväxlaren och `?` (tangent `B`). Den öppnar ett flytande, flyttbart fönster (cyan ram, samma typsnitt, ingen animation) med grupperade knappar för varje tangentbordsfunktion. Varje knapp har svensk etikett och tangenten som liten grå markering under. Av/på-knappar får cyan text, mörkgrön bakgrund och en cyan kantlinje till vänster när de är aktiva; läget målas på den gemensamma 100 ms-ticken och bara ändrade attribut skrivs, så inget flimrar. Klickytor är minst 40 px höga och fungerar med pekskärm. Läge och öppet/stängt sparas i `localStorage`. Panelen ligger under hjälpmodalen (z-index 15 mot 20).
- **Hjälpöverlägg:** en `?`-knapp direkt till höger om vyväxlaren (aria-label *Hjälp*, tangentbordsfokuserbar). Öppnar samma modal som tangenten `?`. Esc stänger, fokus fångas i rutan. Samma typografi, cyan ram. Innehåller tangentbordstabell och avsnittet *Så fungerar Störningsverket*.

## Layout

Grid: 44 px topp, 28 px statusrad, vänsterpanel 280 px, högerpanel 300 px, karta i mitten. På smal skärm staplas panelerna vertikalt. Karta och paneler delar samma vänsterkantlogik — inga flytande färgglada kort.

Zoomförval `1`–`5` sätter synlig radie 5 / 20 / 50 / 100 / 200 km centrerat på `home` (Fotskäl om inget annat angetts). Aktiv ring ritas starkare än övriga förval.

## Gör

- Håll bakgrunden nästan svart; använd cyan/grönt för *system* och bärnsten/orange för *mål och larm*.
- Håll text i den neutrala gröna skalan, inte neon på brödtext.
- Ge alltid UTC och lokal tid samtidigt.
- Visa osäkerhet och källstatus i statusraden.
- Behåll tangentbordsvägen som förstahandsval.

## Gör inte

- Ljust tema, vita bakgrander, material-skuggor eller avrundade “appkort”.
- Officiella Försvarsmakts- eller Saab-logotyper, kronor, heraldiska vapen, förbandsmärken.
- Blinkande/strobande larm (även för P1).
- Påhittade klassificeringsstämplar (HEMLIG, HEMLIG/AVGRÄNSAD, osv.).
- Påstående att detta är ett tjänstesystem, StriC-klient eller Giraffe-HMI.


## Vylägen

En segmenterad kontroll i mitten av topplisten växlar mellan tre lägen. Samma typografi, antialiasing och gemensamma tick (klocka, pekaravläsning, statusrad) gäller i alla lägen. `V` stegar igenom lägena; knapparna i listen gör samma sak.

| Läge | Kod | Vad som visas |
| --- | --- | --- |
| C2 | `c2` | Militärinspirerad radaryta: MapLibre, avståndsringar, H3-hex, NIC-flaggade luftfartyg som punkter, svepline. Sidopaneler för larm och måldata. |
| RUTNÄT | `alt` | Alternativ rutnätsvy (GPSJAM-liknande andel störda): Leaflet på mörkfiltrerade OSM-rasterbrickor, flygplanssilhuetter, rektangulärt lat/lon-rutnät med nivåerna låg &lt; 2 %, medel 2–10 %, hög &gt; 10 % (andel *unika* luftfartyg, inte H3 eller formeln med `n_bad - 1`). Egen sidopanel med lager, tidsfönster, statistik och flagglista. |
| DELAD | `split` | Båda kartorna sida vid sida, samma mittpunkt och zoom. Panorering eller zoom i den ena följs av den andra. C2-sidopanelerna döljs så att jämförelsen får yta. |

Tangenten `F` växlar AIS-fartygslagret i C2-vyn (`V` är reserverad för vyväxling). Inga nya typfamiljer: IBM Plex Mono även i rutnätspanelen och Leaflet-popupar.

## Nya lager och lägen (v0.2)

| Tangent | Funktion | Utseende |
| --- | --- | --- |
| `P` | Spoofing-lager | Ihåliga rosa ringar (`--spoof: #FF4F9A`) och streckade hopplinjer. Egen färg så att spoofing aldrig förväxlas med störning (fyllt bärnsten/orange). Larm i listan får rosa titel och vänsterkant. |
| `K` / `Shift+K` | Sannolikhetskarta för störkällan / räkna om | 10 km-rutor i bärnstensskala efter relativ sannolikhet, låg opacitet, tunn kontur runt 50 %-området. Ritas under hexlagret. |
| `Shift+U` | Utjämnad sannolikhetskarta på/av | PÅ: steglös räckvidd, mjuk avskärning, lätt gaussisk utjämning. AV: v0.5.0-banden. Sparas i prefs.json. |
| `Y` | Uppspelning | Ram med cyan kant längst ned i kartytan: läge, hastighet, tidslinje, tid (UTC), bild n/N. Uppspelningsklockan drivs av samma 100 ms-tick som alla avläsningar — ingen egen timer, inget flimmer. Kartdata byts bara när en ny bild nås. |

Statusraden har fått `XS` (korsvalidering överens/jämförda), `SANNOLIKHET` (50/90 %-yta) och `SPF` (luftfartyg med spoofingindikation).

## Nytt i v0.3

- **Infokort (hovring/tryck).** Samma kort i C2, RUTNÄT och DELAD: mörk panel, 1 px grön kant, rubrikrad med etikett FLYG (grön) eller FARTYG (cyan) och anrop/namn, typrad i bärnsten, därefter nyckel/värde-rader i versaler (REG, ANROP, OPERATÖR, HÖJD, FART, KURS, SQUAWK, NIC/NACP, KÄLLA respektive MMSI, FLAGGA, ANROP, IMO, FART, KURS, DESTINATION). Kortet målas på den gemensamma 100 ms-ticken och skrivs bara om när innehåll eller läge ändras – inget flimmer. Det vänds åt vänster/uppåt vid kanten. Tryck eller klick låser kortet; `Esc` eller tryck på tom karta stänger.
- **Flygplanssymboler.** Siluetter per klass (tungt, jet, affärsjet, propeller, helikopter, segel, UAV, militärt, markfordon, okänt), mörk fyllning och grön kontur (#7cff6b), orange kontur och 15 % större vid GNSS-degradering (#ff7a18). Roteras efter kurs. Spoofing (rosa ring) och P1-markörer ritas ovanpå.
- **Ringcentrum.** `C` växlar PEJLPLATS (fast på pejlplats, standard Fotskäl) / KARTA (kartans mitt). Ringar, svep och BRG/RNG följer valet; pejlplatsmarkören står kvar. Statusraden visar RING PEJLPLATS / RING KARTA.
- **Zoom 500 km och REGION.** `6` och `7`; REGION passar in hela `coverage.bbox`.
- **Logotyp.** Den vita monokroma ordbilden (symbol + ”Störningsverket PEJL m/26”) i topplistens vänstra hörn och i hjälprutans rubrik (från v0.3.1). Logotypens blå/gula används bara som liten accent; radarpaletten och det enda typsnittet gäller i övrigt. Se [brand.md](brand.md).
- Teckensnittet saknar pilsymboler och U+2212; skriv ord och vanligt minustecken.

## Stapling (v0.3.1)

Kartorna (`#map` för C2 och `#alt-map` för RUTNÄT) och deras paneler är egna staplingslager (`isolation: isolate; z-index: 0`). Leaflets lager (z-index 400–1000) och MapLibres kontroller stannar därför inne i kartan. Ovanpå kartorna gäller en fast skala i `style.css`:

| Lager | z-index |
| --- | --- |
| Inne i C2: svep 2, hårkors 3, avståndsetikett 4, hörnvärden 5, infokort 7 | (inom kartan) |
| Tidslinje (uppspelning) | `--z-hud` 100 |
| REGLAGE | `--z-reglage` 1500 |
| Kartmeny (högerklick) | `--z-ctx` 1600 |
| Dialoger (ANGE PEJLPLATS, INSTÄLLNINGAR) | `--z-dialog` 1700 |
| Hjälp och trendpanel | `--z-help` 1800 |

`scripts/check_stacking.py` öppnar varje överlägg i varje vy i en riktig webbläsare och kontrollerar med `document.elementFromPoint` att det ligger överst. Det körs också i testsviten.

## ANGE PEJLPLATS-dialogen

Liten mörk ruta med cyan kant: NAMN, LATITUD och LONGITUD (tabellsiffror), knapparna KARTANS MITT, ÅTERSTÄLL: FOTSKÄL, AVBRYT och SPARA (Enter). Esc stänger. Fel visas i bärnsten under fälten, och sökvägen till `config.yaml` står längst ner.

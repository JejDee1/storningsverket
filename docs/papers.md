# Störningsverket: artiklar, metoder och rättelser

Det här dokumentet listar **bara verkligt hämtade källor**, vad vi implementerat, var vi förenklar, och vad den syntetiska valideringen visade. Inga DOI eller formler är påhittade.

## 1. Liu, Lo, Blanch, Chen & Walter (2025) — NLS-lokalisering

- Zixi Liu, Sherman Lo, Juan Blanch, Yu-Hsuan Chen & Todd Walter. *Locating GNSS Interference Sources using ADS-B with Non-linear Least Squares.* **NAVIGATION**, 72(3), 2025. [https://doi.org/10.33012/navi.716](https://doi.org/10.33012/navi.716) / [HTML](https://navi.ion.org/content/72/3/navi.716). **CC BY 4.0.**
- Idé: NIC används som proxy för GNSS-mottagningskvalitet (NIC sänds i varje positionsmeddelande, till skillnad från NACp). Under normal drift kräver [14 CFR § 91.227](https://www.ecfr.gov/current/title-14/chapter-I/subchapter-F/part-91/subpart-C/section-91.227) NIC ≥ 7 (Rc < 0,2 NM). Pappret skattar störarens läge och sändareffekt genom ickelinjär minsta-kvadrat mot fri rymd / Friis, och testade algoritmen på en händelse vid Denver (KDEN) 2022 (fel i storleksordningen 0,1° i lat/lon i deras körning).
- Antaganden i pappret som vi **inte** tar bort i dokumentationen: en enda **statisk**, kontinuerligt sändande, omnidirektionell störare; fri rymd utan terrängskugga; tillräcklig ADS-B-täckning så att rapporter inte försvinner av radiorsaker.
- **NIC = 0:** pappret antar att mottagen störning då överstiger en konservativ tröskel på **25 dB-Hz ≈ −115 dBW**.
- **NIC 1–6:** pappret säger uttryckligen att inversion till en entydig mottagen effekt är svår. Vi **uppfann inte** en NIC-till-effekt-tabell.

### Vad koden gör (och inte gör)

`storningsverket.localize.nls` är *inspirerad* av pappret, inte en rad-för-rad-reproduktion av deras estimator, osäkerhetsgränser eller sannolikhetsheatmap. Kostnaden är en gångjärnsförlust:

- NIC ≥ 7: bestraffa om predikterad fri-rymd-Pr ligger *över* −115 dBW.
- NIC = 0: bestraffa om Pr ligger *under* −115 dBW.
- NIC 1–6: endast en svag dragning mot tröskeln (vi inverterar inte NIC).

Sökningen är ett grovt-till-fint rutnät över lat/lon och ett litet antal sändareffekter. Ingen bootstrap, inga papperts exakta NIC∈[1,6]-modeller.

## 2. Schäfer, Sõeruer, Kippak & Sadrak (2023) — radiohorisont

- Matthias Schäfer, Steve Sõeruer, Taavi Kippak & Erkki Sadrak. *Jammer on the Horizon: A Robust Method for GPS Jammer Localization Using ADS-B Data.* Proceedings of the 36th International Technical Meeting of the Satellite Division of the Institute of Navigation (ION GNSS+ 2023), s. 4183–4196. [ION-abstrakt](https://www.ion.org/publications/abstract.cfm?articleID=19393), [författar-PDF (RPTU)](https://disco.cs.rptu.de/downloads/publicationfiles/jammer_on_the_horizon.pdf).
- Idé: när störningen är tillräckligt stark för att fylla störarens **radiohorisont** markerar *start och slut* på en NIC-anomali att ett luftfartyg korsar den horisonten. Cirklar (eller ekvivalent minsta kvadrat mot horisontavståndet) skär varandra i störarens läge. Metoden är avsedd för stora händelser med gles trafik, inte som ersättning för närzonsmetoder.
- Tröskel i pappret: de valde 6 som avvägning och behandlar NIC-värden på **5 eller lägre** som anomala (normal NIC typiskt 7–10).
- Radiohorisonten beskrivs kvalitativt som typiskt 400–500 km för luftfartyg på marschhöjd. Vi använder den vanliga 4/3-jord-approximeringen `d_km = 4.12 * (√h_tx + √h_rx)` med höjd i meter — **det är inte en formel kopierad ur pappret**, utan en standardmodell för samma fysik.

## 3. Enkel horisontmetod: första NIC 1–6

- Första unika rapport med **NIC 1–6** per luftfartyg i ett **3-timmarsfönster** behandlas som en punkt på radiohorisonten; horisontcirklar skär varandra i ett rutnät.
- Samma horisontidé som Schäfer et al. 2023, i förenklad form.

### Rättelse av den enkla metoden

En flygning som går direkt från NIC ≥ 7 till **NIC = 0** (vanligt i både Liu-scenarier och vårt syntetiska starka fall) fångas **inte** av NIC 1–6. I syntetiska tester blev NIC 1–6-urvalet tomt precis då horisontmetoden behövde punkterna. **Korrektionen:** använd Schäfers start/slut-korsningar (NIC ≤ 5, inklusive 0) när minst tre sådana finns; fall tillbaka på första unika NIC 1–6 annars. Båda räkningarna redovisas i resultatet.

## 4. Integritet under spoofing / jamming

- 14 CFR § 91.227 och RTCA DO-260B: NIC ≥ 7 är ett *driftskrav* för ADS-B Out, inte ett bevis för att positionen är osedd eller oangripen.
- Liu et al. (2020), *Characterization of ADS-B Performance under GNSS Interference*, ION GNSS+ 2020, [https://doi.org/10.33012/2020.17675](https://doi.org/10.33012/2020.17675), ligger till grund för Lius val av NIC som proxy.
- Stanford GPS Lab har publicerat ION ITM-arbeten om spoofing-observationer, bland annat PDF:erna [Lo ION ITM 2025](https://web.stanford.edu/group/scpnt/gpslab/pubs/papers/Lo_ION_ITM_2025_Russia_Spoofing.pdf) och [Lo ION ITM 2026](https://web.stanford.edu/group/scpnt/gpslab/pubs/papers/Lo_ION_ITM_2026_Observations_of_Spoofing.pdf). Vi citerar URL:erna som vi faktiskt nådde; vi återger inte detaljerade sifferresultat som vi inte extraherat ur PDF:en i den här milstolpen.
- **Konsekvens för oss:** låg NIC är ett jamming-*lämpligt* tecken, inte ett spoofing-kriterium. Ett spår med fortsatt hög NIC men orimlig positionsgeometri måste behandlas separat (senare spårkonsistens / EW-klass). Att likställa “NIC hög ⇒ ingen störning” är fel.

## 5. GPSJAM-aggregering (redan i ingest)

Hex-procenten `100 * max(0, n_bad - 1) / (n_good + n_bad)` med band 2 % / 10 % följer den publika GPSJAM-formeln. GPSJAM:s FAQ publicerar **inte** ett NIC/NACp-gränsvärde; vår flaggning NIC < 7 / NACp < 8 kommer från 14 CFR § 91.227 och Liu et al. 2025, inte från en påstådd “GPSJAM-cutoff”.

## 6. Syntetisk validering (körs i `tests/test_localize.py`)

Scenariot: känd störare i 57,50 N, 13,00 E, 16 spår in mot störaren på FL350.

1. **Stark störare som fyller radiohorisonten** (Schäfers antagande): horisont-LS återfann läget inom **25 km**.
2. **Svagare störare** vars fri-rymd-radie är tydligt innanför horisonten: horisontmetoden blir **systematiskt för vid** (korsningarna ligger inte på radiohorisonten). NLS-metoden hade **mindre fel** än horisontmetoden och under 40 km i samma scenario.

Det är den konkreta rättelsen: använd inte horisontfitten ensam när den påverkade radien inte når horisonten. I drift redovisas båda skattningarna, med metodnamn och varningstext.

## 7. Begränsningar

- Ingen terräng, ingen flerstörare, ingen rörlig sändare, ingen uppmätt RF-effekt.
- NIC saknas i OpenSky-anonyma state-vektorer (redan dokumenterat i ADS-B-klienten).
- Resultatet är ett *sökområde*, inte en bevisad koordinat.

## 8. Mjukvaruinferens av GNSS-band

Störningsverket har **ingen radio**, ingen spektrumanalys och ingen I/Q-ström. Bandhypoteser är därför enbart slutledningar från ADS-B/AIS-fält.

Vad vi *kan* säga, med låg till måttlig konfidens:

- Civilt ADS-B Out bygger position och NIC typiskt på **GPS L1 C/A**, ibland med SBAS på L1. Det följer av hur ADS-B-utrustning specificeras (14 CFR § 91.227, RTCA DO-260B), inte av ett uppmätt spektrum i den här programvaran.
- En geografisk NIC-degradering är därför *förenlig med* störning som påverkar L1-tjänsten transpondern använder. Modulen märker detta `l1_likely` och sätter ett **hårt tak på konfidensen (0,55, 0,58 om AIS samtidigt syns i samma celler)**.
- **L2, L5, E5a och övriga band kan varken bekräftas eller uteslutas.** Ett luftfartyg med flerfrekvensmottagare kan i teorin behålla integritet när bara en bärvåg störs; vi ser inte mottagartypen i ADS-B.
- Samtidig AIS-anomali i samma H3-cell ger bara *svagt* stöd (civil AIS är typiskt också GPS L1) och blandas inte ihop med ett RF-bevis.
- Hög NIC tillsammans med orimlig positionsgeometri klassas `spoofing_like`, **utan bandetikett**. Spoofing är en signaturfråga, inte en bandmätning (se avsnitt 4).

Implementation: `storningsverket.infer.bands.infer_bands`, `GET /api/bands`. Formeln är heuristisk och dokumenterad i koden; den ska inte citeras som om den stod i Liu eller Schäfer.


## 9. EW-signatur / störarklass (grov)

`GET /api/ew` sätter en **grov etikett** på den aktuella ADS-B-snapshoten: `wide_area_degradation`, `intermittent`, `spoof_like`, `sparse_degradation`, `nominal` eller `insufficient_data`. Konfidensen är medvetet låg (tak 0,55).

Det är *inte* en identifiering av sändartyp, vågform eller typbeteckning, och koden beskriver inte hur en störsändare byggs. Etiketterna följer mönster som diskuteras i avsnitt 1–4: samtidig NIC-sänkning med rimliga spår (jamming-liknande i ADS-B), upprepade övergångar (intermittent / randzon), respektive hög NIC med inkonsistent geometri (spoofing-liknande).

## Sannolikhetskarta (i stället för en punkt)

`localize/heatmap.py` behåller hela kostnadsytan från horisontanpassningen och den Liu-inspirerade NLS:en i stället för bara minimum. För varje 10 km-ruta i ett 500 × 500 km-rutnät runt pejlplatsen:

\[
\log L_m = -\tfrac12\, n_\mathrm{eff}\, \frac{c_m - c_{m,\min}}{\sigma_m^2},\qquad
\sigma_m^2 = \max(c_{m,\min},\ \text{golv}_m),\qquad n_\mathrm{eff} = \min(n, 30)
\]

Golvet är 4 dB² för NLS och (10 km)² för horisonten. Om horisontmodellens bästa passning är sämre än 30 km RMS och NLS finns, utesluts horisonten ur kartan — då är störsändaren troligen svag och ligger långt innanför radiohorisonten, där den modellen är systematiskt fel (se avsnittet om syntetisk validering). Metoderna kombineras annars genom att log-sannolikheterna adderas, och rutorna normeras så att summan blir 1. Rutorna som rymmer 50 %, 90 % och 99 % av massan sparas; ytan för 50 % och 90 % visas i statusraden.

**Utjämnad karta (v0.6.0, `Shift+U`).** I läge PÅ minimeras kostnaden per ruta över en steglös räckvidd \(r_p\) (gyllene snittet i \(\log r_p\) mellan de fasta stegen närmast det bästa), det hårda taket \(\min(e^2, T)\) ersätts av en mjuk, begränsad variant \(\big((e^2)^{-4} + T^{-4}\big)^{-1/4}\) med samma tak \(T = 80^2\) km², och vikterna jämnas ut med en gaussisk 3×3-kärna (σ ≈ 1 ruta) före 50/90/99 %-områdena. En obegränsad Cauchy-term provades men drog skattningen 30–170 km mot avlägsna avvikare. Kandidatval, rangordning och kvalitet tas alltid från den bandade v0.5.0-skattningen; den utjämnade punkten används bara om den ligger inom källans 50 %-radie.

**Begränsningar:** \(n_\mathrm{eff}\) är en medveten dämpning — proverna från samma flygplan är inte oberoende. Modellen är fri rymd plus 4/3-jordhorisont på ett plant lokalt rutnät, så kartan är en *relativ* sannolikhet under de antagandena, inte en kalibrerad. Med få degraderade flygplan blir kartan bred, vilket är avsiktligt. Kartan räknas när `POST /api/localize`, `stv localize` eller Shift+K körs och sparas i SQLite-tabellen `heatmaps`; `GET /api/heatmap` returnerar den senaste (eller den som gällde vid `?at=` under uppspelning).

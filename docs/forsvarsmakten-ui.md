# Offentliga källor om svensk C2-/radar-presentation

Det här dokumentet samlar **enbart offentliga** beskrivningar av Försvarsmaktens och svensk industris lednings- och radarpresentation, och skiljer tydligt på vad som är *dokumenterat* i källan och vad som är *vår inferens* när vi formgav Störningsverkets dashboard.

- Inget hemligstämplat, läckt eller internt material har använts.
- Inga officiella insignier, kronor, vapen eller produkt-GUI har kopierats.
- UI:t är en civil inspirerad lägesbild, inte en rekonstruktion av StriC, Giraffe C4I eller 9LV.

Sökning gjordes 2026-11-30 mot öppna produktsidor (Saab), offentliga produktblad och historiska öppna artiklar i *FlygvapenNytt* som publicerats av FHT.

## Dokumenterat (med URL)

### StriC / Stril — uppgifter och roll, inte skärmlayout

Offentliga *FlygvapenNytt*-artiklar (via FHT) beskriver **StriC** (stridsledningscentral) som kärnan i **Stril 90**, inte ett “System 900”. StriC tar emot data från radar och andra sensorer som datameddelanden och *presenterar informationen i sin helhet för operatörerna*. Insamlad sensordata ligger till grund för en bearbetad luftlägesbild (målspår och mållägen kompletteras med övrig information). Huvuduppgifter: sammanställa luftläge, stridsleda militärt flyg, samordna luftvärn, flygtrafikleda transportflyg och ge förvarning. Systemet byggdes av kommersiellt tillgängliga produkter och skulle kunna modifieras över tid.

Källor:

- *FlygvapenNytt* 5/97–1/98, “StriC”, via FHT: https://fhtprov.se/bilder/Flygvapnet/Flygvapennytt/fv_nytt_5_97_1_98_stric.pdf
- *FlygvapenNytt* 3/91, “SYSTEM STRIC”, via FHT: https://fhtprov.se/bilder/Flygvapnet/Flygvapennytt/fv_nytt_3_91_system_stric.pdf
- *FlygvapenNytt* 2/2000, om nya stridsledningscentraler: https://www.fht.nu/bilder/Flygvapnet/Flygvapennytt/fv_nytt_2_2000_ny_rrspa_o_stridsled.pdf

Dessa texter beskriver **funktion och organisation** (vad som ska visas: luftläge, spår, status) men publicerar **inte** färgpalett, typografi, tangentbordsschema eller pixlar från operatörsskärmen. Sådan detalj finns inte i materialet ovan.

Historisk sensorfamilj nämns offentligt (t.ex. PS-860, PS-870, FSR 890 i samma artiklar). **PS-90, Arthur och Giraffe** förekommer som öppna produktnamn hos Saab; inga operativa HMI-manualer eller skärmdumpar från Försvarsmaktens instanser har använts här.

### Saab Giraffe C4I och radaroperatörsstationer

Saabs offentliga produktsida för Giraffe C4I beskriver en modulär C2-plattform för luft-/sjö-/markbild, övervakning, “sense and warn”, vapenlokalisering och luftförsvar. En Giraffe-integration kan ha **en eller två operatörsstationer i radarhytten**. Giraffe AMB D beskrivs som en självförsörjande 20-fots hytt med **2–3 arbetsstationer**, hög uppdateringstakt (en sekunds återbesök anges) och stöd för att *prioritera hot* och tilldela verkan.

- https://www.saab.com/products/giraffe-c4i
- https://www.saab.com/products/giraffe-amb-d

### Saab Multi Function Console / 9LV — interaktionsprinciper

Offentliga produktblad och sidor för Saabs MFC (används tillsammans med 9LV Combat Management System) dokumenterar bland annat:

- En stor **Main Tactical Display** plus en mindre **Touch Input Display (TID)** där “soft-keys” är ordnade i en menyträdsstruktur så att operatören når primära funktioner utan att tappa den taktiska bilden.
- Filosofin **“One Button, One Function”** (även beskriven för Sea Giraffe-relaterad HMI i Saabs marina produktkatalog).
- Tangentbord, styrkulor/joysticks, **statusindikatorer**.
- “Smooth zooming and off centering” så att operatören inte behöver *återanskaffa* lägesbilden efter en zoom — det anges uttryckligen som ett sätt att sänka mental last (MFC Mk4-bladet).
- Future Operator Workspace: “clear and distinct presentation of the tactical and operational environment”, sidomonitorer, huvuddisplay, pekskärm, tangentbord; reducerad mental last och snabbare beslutsfattande (koncept, DSEI 2023).

Källor:

- https://www.saab.com/products/multi-function-consoles
- https://www.saab.com/globalassets/products/surveillance/multi-function-consoles/saab-mfc-mk-4-product-datasheet.pdf
- https://www.saab.com/contentassets/0398b150c29b4f53978b98fd4087ebf5/saab-mfc-mk-ii-product-datasheet.pdf
- https://www.saab.com/products/future-operator-workspace
- https://www.saab.com/newsroom/press-releases/2023/saabs-future-operator-workspace-concept-first-shown-at-dsei-2023
- Saab Naval Product Catalogue (HMI-avsnitt, “One Button, One Function”): https://www.saab.com/contentassets/3c086fb5a19d42d285e84df9a82ac108/saab-0516-naval-product-catalogue_2024_final_241014.pdf

Dessa källor dokumenterar **konsolens fysiska layout och några interaktionsmål**. De publicerar inte Försvarsmaktens färgkoder, larmprioritetsskala eller exakta kortkommandon.

## Inferens (våra designval, inte dokumenterade FM-specifikationer)

Följande är **inte** hämtat från en officiell HMI-specifikation. Det är civila val som *rimmar med* de offentliga principerna ovan, plus vanlig kart-/radar-praxis:

| Val i Störningsverket | Varför vi gjorde det | Vad som *inte* är dokumenterat |
| --- | --- | --- |
| Mörk kolbakgrund, cyan/grön systemfärg, bärnsten för mål | Nattarbete, hög kontrast mot kartan, tydlig skillnad system vs. mål | Ingen offentlig FM-palett har återfunnits; neon-svepline är en civil “radar”-gestaltning |
| Fast statusrad (feed, uppdatering, larmantal) | Saab nämner statusindikatorer; operatören ska inte jaga systemhälsa i menyer | Exakt innehåll i en FM-statusrad är okänt |
| Zoomförval 5/20/50/100/200 km med ringar kring hem | “Smooth zoom” + att inte tappa lägesbilden; avståndsringar är vanlig radar-/C2-praxis | Ingen källa anger just dessa radier eller tangenterna 1–5 |
| Tangentbord först (pilar, Tab, Enter, Esc, lager-tangenter) | Offentliga konsoler har fysiskt tangentbord och “one button, one function”; vi vill att mus ska vara valfri | Inget officiellt keymap är publicerat |
| Knappanelen REGLAGE (alla tangentfunktioner som knappar, flyttbart fönster) | Rimmar med MFC:s *Touch Input Display* och “One Button, One Function”: en knapp gör en sak, primära funktioner nås utan att tappa kartan, och pekskärm eller mus räcker när tangentbordet inte är praktiskt | Ingen källa beskriver TID-menyns innehåll eller layout; grupperingen (Vy, Zoom, Panorera, Lager, Larm och mål, Uppspelning, Data) är vår |
| P1/P2/P3 utan blink | Offentligt talas om att *prioritera hot*; blinkfri betoning minskar belastning och undviker strobe | Ingen officiell P1/P2/P3-skala eller färgsättning är publicerad i källorna |
| Lager som kan slås av/på var för sig | Operatören ska kunna rensa bilden; TID/menyträd nämns som sätt att nå funktioner utan att tappa kartan | Lageruppsättningen är vår |
| UTC + lokal tid, lat/lon + MGRS, bäring/avstånd från hem | Standard för lägesbild och navigering; MGRS är ett öppet NATO/civil rutnätsformat | Inte en dokumenterad StriC-widgetlista |
| Svepline-animation | Rent visuell, civil konvention för “radarskärm” | Inte dokumenterad som del av StriC eller Giraffe-HMI i källorna ovan |

Om en senare offentlig källa ger mer precis HMI-vägledning ska det här dokumentet uppdateras, och inferensmarkeringen ska behållas tills dess.

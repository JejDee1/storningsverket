# X-bot för Störningsverket — forskningsunderlag och plan

Projektet heter nu **Störningsverket – Pejl m/26** (kort STV). Inspirerad av auonssons ARA.


**Status:** endast research och plan. Inget X-konto skapas i det här arbetet, och ingenting publiceras.

**Forskningsdatum:** 30 november 2026 (Europe/Stockholm). Officiella X-dokument hämtades samma dag från [docs.x.com](https://docs.x.com). Priser och policyer kan ändras; Developer Console visar alltid aktuella API-priser.

**Mål (senare, efter Joels uttryckliga godkännande):** ett nytt, tydligt botmärkt X-konto som automatiskt sprider utdata från lokala Störningsverket (Pejl m/26, kort STV) på Joels Windows-dator i Fotskäl — störningshändelser, lokaliseringar med konfidens, tysta perioder, NOTAM-korrelationer och försiktiga EW-signaturflaggor. Allt ska vara gratis och öppen källkod. Den här filen beskriver vad som är möjligt 2026 och hur det bör byggas, inte ett uppdrag att sätta upp kontot nu.

**Kodplacering när implementationen görs:** paketnamnet i det här repot är `storningsverket` (`src/storningsverket/`). Modulen bör ligga i `src/storningsverket/xbot/`.

---

## 1. Sammanfattning: är det genomförbart gratis?

**Policy:** ja, ett automatiskt *nyhets-/varningskonto* är tillåtet enligt X:s Developer Guidelines, förutsatt att kontot är märkt som automatiserat, drivs via officiell API (inte web-skrapning eller webbläsarstyrning), inte skickar oönskade @omnämnanden eller svar, och ger tydligt mervärde (t.ex. brotts-/katastrof- eller vädervarningar nämns som tillåtna exempel). Se avsnitt 3.

**Ekonomi och API:** nej, det finns **inget allmänt gratislager (Free tier) för nya utvecklare** att skriva inlägg med i slutet av 2026. Självbetjäningen är **pay-per-use**: förbetalda krediter, utan månadsabonnemang. Ett vanligt inlägg kostar **0,015 USD**; ett inlägg **med URL kostar 0,20 USD**. Mediauppladdning v2 finns och är tillgänglig på pay-per-use (den officiella prislistan tar *inte* betalt per `POST /2/media/upload`, men *Media Metadata* kostar 0,005 USD). Se avsnitt 2.

**Slutsats och rekommendation:** bygg publiceringspipelinen lokalt med **dry-run som standard**, kö i samma SQLite-databas som plattformen (`data/stv.sqlite`), och använd **Bluesky (AT Protocol) och ev. Mastodon som primära gratiskanaler**. Implementera X-klienten färdig men håll den avstängd tills Joel aktivt väljer en av: (a) manuell publicering från utkastkö, (b) ansökan om *Public Utility*-åtkomst (osäker, inte självbetjäning), eller (c) pay-per-use med strikt spending limit — vilket *inte* är nollkostnad, även om några bonuscredits kan fås efter ett första kortköp. Skapa inte kontot och köp inte krediter i det här skedet.

---

## 2. X API sent 2026 — tiers, priser, gränser, endpoints

### 2.1 Tiers: Free/Basic/Pro som självbetjäning

Den 6 februari 2026 lanserade X officiellt **X API Pay-Per-Use**. Enligt changelog:

- Ny Developer Console: [console.x.com](https://console.x.com)
- Officiell SDK: XDK (`pip install xdk`)
- *Public Utility Apps* fortsätter få **gratis skalad åtkomst**
- Nyligen aktiva *Legacy Free*-användare fick en engångsvoucher på 10 USD
- Vid lanseringen stod också att Basic- och Pro-abonnemang *fortfarande fanns kvar* och att befintliga prenumeranter kunde välja pay-per-use

Källa: [X API changelog, 6 februari 2026](https://docs.x.com/changelog.md) och tillkännagivandet [Announcing the launch of X API Pay-Per-Use pricing](https://devcommunity.x.com/t/announcing-the-launch-of-x-api-pay-per-use-pricing/256476) (community-inlägget gav HTTP 403 vid hämtning 30 nov 2026; innehållet citeras därför från den officiella changeloggen).

**Läget 30 november 2026:** den officiella prissidan beskriver *enbart* pay-per-use (förbetalda krediter, inget abonnemang, inget minimiköp) plus Enterprise. Den listar inte längre Free, Basic eller Pro som något en ny utvecklare kan teckna. Se [X API pay-per-usage pricing and credits](https://docs.x.com/x-api/getting-started/pricing.md) och [developer.x.com/#pricing](https://developer.x.com/#pricing).

**Overifierat i officiell changelog:** flera tredjepartskällor (t.ex. branschbloggar under hösten 2026) uppger att Basic avvecklades efter 1 juni 2026 och Pro efter 1 september 2026. Det har **inte** kunnat bekräftas i den officiella changeloggen som hämtades 30 nov 2026. Praktiskt spelar det mindre roll för ett *nytt* projekt: självbetjäningen som visas officiellt nu är pay-per-use.

En mening i [Developer Guidelines](https://docs.x.com/developer-guidelines.md) nämner fortfarande att kommersiell användning kräver *appropriate paid tier* och att *free tier is non-commercial only*. Det ser ut som kvarlämnad text från den äldre tier-modellen. Riktlinjerna i övrigt pekar på pay-per-use och Public Utility; lita på prissidan och Developer Console.

### 2.2 Priser (officiell tabell, 30 nov 2026)

Från [pricing.md](https://docs.x.com/x-api/getting-started/pricing.md). Priser kan ändras; kontrollera alltid Developer Console.

**Skriv (per request):**

| Åtgärd | Pris |
| --- | ---: |
| Post: Create | 0,015 USD |
| Post: Create (with URL) | 0,200 USD |
| Post: Create (summoned) | 0,010 USD |
| Media Metadata | 0,005 USD |
| Interaction: Delete | 0,010 USD |

**Läs (per returnerad resurs):** t.ex. Post read 0,005 USD, User read 0,010 USD. *Owned reads* (egen app, egen data, t.ex. `GET /2/users/{id}/tweets` när `{id}` är appägaren) 0,001 USD. Pay-per-use är takat till **3 miljoner Post reads per faktureringsmånad**; däröver hänvisar X till Enterprise.

Deduplicering av läsningar inom ett UTC-dygn är en *soft guarantee*. Negativ kreditbalans blockerar anrop tills krediter fylls på. En *spending limit* per faktureringscykel kan sättas i konsolen — obligatoriskt om X-vägen någonsin aktiveras.

**URL-tillägget är avgörande för Störningsverket.** Ett dygnsdigest med länk till karta eller NOTAM kostar mer än tretton rena textinlägg. Mallarna nedan är därför **text-first och undviker URL:er** i löpande X-inlägg. Kartan ska bifogas som *bild*, inte som länk, om X används.

**Mediauppladdningens pris:** den officiella skrivtabellen listar inte `POST /2/media/upload`, `.../initialize`, `.../append` eller `.../finalize` som debiterade operationer (30 nov 2026). Däremot kostar **Media Metadata 0,005 USD**. Inlägget som *använder* bilden debiteras som vanligt (0,015 USD utan URL). **Flagga:** om konsolen visar ett annat pris gäller konsolen. Räkna inte media som bevisat helt gratis i evighet.

### 2.3 Rate limits (API, inte kontolimits)

Från [X API Rate Limits](https://docs.x.com/x-api/fundamentals/rate-limits.md), hämtad 30 nov 2026. Svarshuvuden: `x-rate-limit-limit`, `x-rate-limit-remaining`, `x-rate-limit-reset` (Unix-tid). HTTP 429 vid överskridande.

| Endpoint | Per app | Per user |
| --- | ---: | ---: |
| `POST /2/tweets` | 10 000 / 24 h | 100 / 15 min |
| `DELETE /2/tweets/:id` | — | 50 / 15 min |
| `POST /2/media/upload` | 50 000 / 24 h | 500 / 15 min |
| `GET /2/media/upload` | 100 000 / 24 h | 1 000 / 15 min |
| `POST /2/media/upload/initialize` | 180 000 / 24 h | 1 875 / 15 min |
| `POST /2/media/upload/:id/append` | 180 000 / 24 h | 1 875 / 15 min |
| `POST /2/media/upload/:id/finalize` | 180 000 / 24 h | 1 875 / 15 min |
| `POST /2/media/metadata` | 50 000 / 24 h | 500 / 15 min |

Per-user-gränser gäller med OAuth 1.0a eller OAuth 2.0 *user context*. Dessa API-tak är mycket högre än vad ett seriöst varningskonto bör publicera, och högre än typiska *plattformsgränser* för vanliga konton (se 3.4). Designen ska styras av säkerhetskadens, inte av API-taket.

### 2.4 Endpoints: skapa inlägg och ladda upp media

**Skapa inlägg:** `POST https://api.x.com/2/tweets`  
Dokumentation: [Create or Edit Post](https://docs.x.com/x-api/posts/create-post.md) (OpenAPI-version 2.175 vid hämtning).

- Kräver **user context**. Scope: `tweet.write` (plus i praktiken `tweet.read` och `users.read`).
- Textkropp t.ex. `{"text": "..."}`.
- Bild: först ladda upp, sedan `{"text": "...", "media": {"media_ids": ["..."]}}`. Upp till 4 foton, eller 1 animerad GIF, eller 1 video.
- **Citatinlägg (`quote_tweet_id`) kräver Enterprise** och finns inte på self-serve/pay-per-use (varning i samma dokument, 30 nov 2026). Störningsverkets bot ska därför inte citera andras inlägg via API.
- 23 februari 2026 införde X ytterligare begränsningar mot programmatiska svar och omnämnanden (se 3.3). Boten ska **aldrig svara eller @nämna**.

**Media v2:**

- Enkel uppladdning av bild: `POST https://api.x.com/2/media/upload` med `media_category=tweet_image`, filen base64 i JSON eller som multipart. JPG/PNG/GIF/WEBP, max 5 MB. Returnerar `media_id`. Se [Upload Media](https://docs.x.com/x-api/media/upload-media.md).
- Chunkad väg (rekommenderas av X även för bilder, obligatorisk för video): `POST /2/media/upload/initialize` → `/{id}/append` → `/{id}/finalize`, ev. polla `GET /2/media/upload`. Se [Media upload endpoints](https://docs.x.com/x-api/media/introduction.md) och [chunked upload](https://docs.x.com/x-api/media/quickstart/media-upload-chunked.md).
- Scope: **`media.write`**.
- Storleksgränser följer **det postande kontots** X Premium/verifiering, inte API-planen.

Båda endpoints är alltså tillgängliga på dagens self-serve-plan — men de är *betalda per inlägg*, inte ett gratislager.

### 2.5 Autentisering

Källor: [Getting Access](https://docs.x.com/x-api/getting-started/getting-access.md), [OAuth 2.0 Authorization Code Flow with PKCE](https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code.md), [OAuth 1.0a](https://docs.x.com/fundamentals/authentication/oauth-1-0a/overview.md).

**Steg för Joel senare (inte nu):**

1. Skapa botkontot (när han beslutar det) och ett separat mänskligt operatörskonto (hans eget).
2. Logga in på [console.x.com](https://console.x.com) med det konto som ska äga appen (lämpligen operatörskontot eller botkontot — se checklistan i avsnitt 6).
3. Acceptera Developer Agreement och Policy, beskriv användningen ärligt: *automated public-interest GNSS interference alerts, no unsolicited replies*.
4. Skapa en app, typ *Automated App or bot* (confidential client). Spara nycklar **omedelbart** (visas bara en gång) i lösenordshanterare, inte i git.
5. Aktivera OAuth 2.0 och ev. OAuth 1.0a i appinställningarna. Callback-URL måste matcha exakt.

**För en bot som postar som sig själv** finns två gångbara vägar:

| Metod | När den passar | Anmärkning |
| --- | --- | --- |
| **OAuth 1.0a user context** med Access Token & Secret för det egna kontot, genererade i konsolen | Enklast för en ensam lokal bot som bara postar som sig själv | Tokens roterar inte av sig själva; måste förvaras mycket säkert. Fortfarande giltig 2026. |
| **OAuth 2.0 Authorization Code + PKCE** med scopes `tweet.read tweet.write users.read media.write offline.access` | Rekommenderas av X för user-context; finkorniga scopes | Access token gäller **2 timmar**. `offline.access` ger refresh token. Refresh tokens roteras — spara den nya atomärt. Authorize-URL: `https://x.com/i/oauth2/authorize`. Token-endpoint: `https://api.x.com/2/oauth2/token`. |

**Bearer Token (app-only) kan inte användas för att skapa inlägg.** Den är till för läsning av publik data, och läsning kostar krediter.

Rekommendation för Störningsverket: implementera **båda**, default till OAuth 2.0 PKCE + `offline.access` om Joel vill ha kortlivade tokens, med OAuth 1.0a som enklare fallback för ett enda eget konto. Använd minsta möjliga scopes (inga `like.write`, `follows.write`, `dm.write`).

### 2.6 "Gratis" X-krediter är inte ett gratislager

[Free credit incentives](https://docs.x.com/x-api/getting-started/free-credits.md) (uppdaterad bl.a. 13 oktober 2026; incitamenten låg under utrullning enligt samma sida):

- **20 USD** efter *första kreditköpet* med första behöriga kredit-/betalkortet (förbetalt kort räknas inte). Att bara spara kortet räcker **inte** (ändrat 13 okt 2026).
- **Matchning av första auto-recharge, max 50 USD**, först när en automatisk påfyllning faktiskt lyckas (inte när inställningen slås på).
- Totalt upp till 70 USD, engångsbelopp, förbrukas före köpta krediter, **upphör efter 3 månader**. Utrullningen var inte nödvändigtvis klar för alla konton.

Det kräver alltså betalkort *och* minst ett köp eller en auto-recharge. Det uppfyller inte kravet "helt gratis, inga betalda tjänster". Planen ska inte förlita sig på de här incitamenten.

---

## 3. Automatiseringsregler, märkning och avstängningsrisk

### 3.1 Vad som är tillåtet

Officiell sammanfattning i [Developer Guidelines](https://docs.x.com/developer-guidelines.md) (hämtad 30 nov 2026). Riktlinjerna länkar också till Help Center: [Automation Rules](https://help.x.com/en/rules-and-policies/x-automation). **Help Center-sidan kunde inte hämtas live** 30 nov 2026 (Cloudflare-skydd, HTTP 403); innehållet nedan baseras därför på Developer Guidelines, som uttryckligen återger kraven för automatiserade konton. Joel bör läsa Help Center-sidan i en vanlig webbläsare innan kontot skapas.

Riktlinjerna listar som **tillåtna** bland annat:

- Automatiskt konto som publicerar schemalagt innehåll (nyheter, väder, citat) — informativt, inga oönskade omnämnanden
- Varningstjänst som publicerar jordbävnings-/katastrofnotiser
- App som publicerar RSS-uppdateringar åt en användare
- Flera *olika* platsbundna varningskonton (innehållet får inte vara duplicerat)

Ett Störningsverket-konto som publicerar *unika, tidsstämplade störningsvarningar* passar den tillåtna kategorin, förutsatt att resten av reglerna följs.

### 3.2 Krav på automatiserade konton

Alla automatiserade konton som använder X API måste enligt riktlinjerna:

1. **Aktivera profilmärket *Automated***, som visas under namn/handle.
2. **Skriva tydligt i bio** att det är en bot och vem som driver den, t.ex. `Bot driven av @JoelHandle`.
3. **Kopplas till ett mänskligt operatörskonto** för ansvar och kontakt.
4. **Respektera opt-out omedelbart** (`stop` och liknande). Även om boten inte svarar i trådar ska den sluta interagera med den som ber om det.
5. **Använda enbart officiell X API.** Skrapning, webbläsarautomation eller inofficiella metoder kan ge *permanent avstängning*.
6. Hålla sig inom rate limits och inte försöka runda dem.

Så aktiveras märket (enligt vanliga beskrivningar av X:s inställningar; **inte verifierat live mot Help Center 30 nov 2026**): på *botkontot*, Settings and privacy → Your account → Account information → Automation → Managing account, och välj det mänskliga operatörskontot. Joel ska följa den officiella hjälptexten den dag han sätter upp det: [Automated account label](https://help.x.com/en/using-x/automated-account-label).

### 3.3 Särskilda begränsningar från 23 februari 2026

Changelog **23 februari 2026**, *Addressing LLM-generated spam*: programmatiska svar via `POST /2/tweets` tillåts på self-serve **bara om ursprungliga inläggets författare har "summoned" boten** (genom att @nämna kontot eller citera ett av dess inlägg). Ytterligare restriktioner gäller programmatiska @omnämnanden och citat. Enterprise undantas. Källa: [changelog](https://docs.x.com/changelog.md) och [community-inlägg](https://devcommunity.x.com/t/x-api-v2-update-addressing-llm-generated-spam/257909).

**Konsekvens för Störningsverket:** noll automatiska svar, noll @omnämnanden, noll citat. Ren *standalone* varningstext (och ev. bild) bara.

### 3.4 Vad som typiskt utlöser begränsning eller avstängning

Från Developer Guidelines (och allmänt gällande X-regler som riktlinjerna hänvisar till):

| Risk | Vad boten ska göra / inte göra |
| --- | --- |
| Identiskt innehåll på flera X-konton | Ett enda X-konto; inga spegelkonton med samma text |
| Trendmanipulation / inlägg om trender för synlighet | Inga trendhashtaggar som inte hör till ämnet |
| Oönskade svar, DM eller @omnämnanden | Aldrig |
| Automatiska likes, massföljning, bulk-engagement | Aldrig. Likes måste vara användarinitierade |
| Icke-API-automation (styra x.com i webbläsare, "ogodkända" posttjänster som loggar in som användaren) | Aldrig. Bara officiell API |
| Vilseledande identitet (låtsas vara människa) | Automated-märke + tydlig bio |
| Hög frekvens / burst från ett nytt konto | Långsam uppvärmning, hårda dygnstak, cooldown |
| Upprepade nästan identiska inlägg | Mallar med unika fält (tid, koordinat, konfidens, event-id); dedup |
| Länkar, särskilt förkortare eller vilseledande omdirigeringar | Undvik URL:er på X av både pris- och spamskäl |
| Känsliga, obelagda anklagelser (t.ex. att peka ut en stat som störkälla) | Se 5.7 — publicera inte aktörspåståenden automatiskt |

**Plattformslimits (skilda från API-limits):** Help Center-sidan [Understanding X limits](https://help.x.com/en/rules-and-policies/x-limits) kunde **inte hämtas** i den här sessionen (samma Cloudflare-hinder; även Wayback Machine svarade med TLS-fel). Tredjepartskällor under 2026 uppger ofta att *overifierade* konton har ett tak omkring **50 originalinlägg och 200 svar per dygn**, uppdelat i kortare fönster, samt följ-gränser (t.ex. 400 följningar/dygn). **Detta är inte officiellt verifierat här.** Räkna med att ett nytt konto kan få telefonverifiering, tillfälliga lås eller striktare dolda tak. Håll den egna kadensen långt under sådana nivåer.

### 3.5 Är ett helautomatiskt nyhetskonto möjligt utan att betala?

- **Regelverket:** ja, typen av konto är tillåten.
- **Officiell X API utan att betala:** i praktiken **nej** för en ny utvecklare, såvida inte X beviljar Public Utility-status (inte självbetjäning, osäker utgång för just det här projektet). Legacy Free finns inte att teckna. Bonuscredits kräver kort och köp.
- **Stabil drift "för evigt" på 0 USD via X:** inte något man kan lita på 2026.
- **Stabil drift på 0 USD totalt:** ja, via **Bluesky + ev. Mastodon + lokal utkastkö**, med X som valfri senare kanal.

---

## 4. Gratis fallbacks (rekommenderad huvudväg)

### 4.1 Bluesky / AT Protocol — primär gratiskanal

API:t är gratis för ett vanligt konto. Officiell guide: [Posting via the Bluesky API](https://atproto.com/blog/create-post) (publicerad 11 augusti 2023; kontrollera ev. nyare SDK-dokumentation). Flöde i korthet:

1. Skapa session med **app-lösenord** (inte kontolösenordet): `POST https://bsky.social/xrpc/com.atproto.server.createSession`
2. Skapa post: `POST .../xrpc/com.atproto.repo.createRecord` med `collection=app.bsky.feed.post` och en record `{text, createdAt}`
3. Bilder laddas upp som blobs och bäddas in i posten

**Skrivgränser** enligt Blueskys egna docs ([Rate Limits](https://github.com/bluesky-social/bsky-docs/blob/main/docs/advanced-guides/rate-limits.md), aktuell källa för den här planen; även [docs.bsky.app/docs/rate-limits](https://docs.bsky.app/docs/rate-limits)): **5 000 poäng/timme och 35 000 poäng/dygn** per konto, där CREATE kostar 3 poäng (teoretiskt upp till 1 666 skapade poster/timme). HTTP-tak på PDS: 3 000 anrop / 5 min per IP. Det är mer än tillräckligt. Massföljning/mass-likes strider mot deras community guidelines — Störningsverket ska bara publicera egna poster.

Använd app-lösenord i miljövariabel, t.ex. `STV_BSKY_HANDLE` och `STV_BSKY_APP_PASSWORD`. Officiella Python-klienter finns; `httpx` (redan i projektet) räcker.

### 4.2 Mastodon — valfri andrakanal

Officiellt och gratis på den instans Joel väljer (t.ex. `mastodon.social` eller en svensk/EU-instans). Dokument:

- [Obtaining client app access](https://docs.joinmastodon.org/client/token/)
- [POST /api/v1/statuses](https://docs.joinmastodon.org/methods/statuses/)
- [Rate limits](https://docs.joinmastodon.org/api/rate-limits/) — **sidan var senast uppdaterad 20 november 2022** vid hämtning; instansadmin kan ha andra tak. Default i dokumentationen: 300 anrop / 5 min per konto och per IP; mediauppladdning 30 gånger / 30 min.

Respektera instansens regler, märk kontot som bot i bio, och masspublicera inte. En miljövariabel `STV_MASTODON_BASE` (instans-URL) + access token.

### 4.3 Manuell godkännandekö och utkast (alltid med)

Oavsett kanal:

- Varje tilltänkt post skrivs först som rad i SQLite (`xbot_outbox`) med färdig text, ev. bildsökväg, skäl (event-id, konfidens) och status `draft`.
- I **dry-run** (default) stannar den där, plus en textfil under `data/xbot/drafts/` som Joel kan klistra in för hand.
- Ett enkelt kommando eller en sida på den lokala dashboarden (`127.0.0.1:8000`) kan visa kön, godkänna, redigera eller förkasta.
- Först när `STV_XBOT_LIVE=1` *och* kanalen är uttryckligen påslagen i config sker nätverksanrop.

Det här är den säkraste vägen de första veckorna, och den enda X-vägen som är helt gratis (Joel klistrar in utkastet själv i X-appen).

### 4.4 Public Utility på X — osäker, men värd att känna till

Changelog 6 februari 2026: *Public Utility Apps continue to receive free scaled access.* Det är den enda officiellt nämnda *fortsatt fria* vägen för skalad API-användning. En GNSS-störningsvarning *kan* ligga nära "public safety / infrastructure alerts", men **X godkänner, man utnämner inte sig själv**.

Ansökningsförfarandet är **inte tydligt dokumenterat** på den prissida och changelog som hämtades 30 nov 2026 (community-inlägget gick inte att läsa, HTTP 403). Tredjepartstexter nämner X Developer Exhibit och en efterföljande begäran. **Flagga: overifierat officiellt.** Om Joel senare vill försöka: beskriv användningen ärligt i Developer Console, publicera källkoden (det här publika repot), och följ den process X då anvisar. Räkna inte med godkännande i tidsplanen.

---

## 5. Publiceringsplan

### 5.1 Kadens

Tidszon: **Europe/Stockholm**. Hellre för få inlägg än för många.

| Typ | När | Tak |
| --- | --- | --- |
| Dygnsdigest | En gång per dygn, förslagsvis 07:00 | Alltid max 1 |
| Högkonfidens-lokalisering (ny eller väsentligt uppdaterad) | Eventdriven | Ingår i eventtaket |
| Tyst period start/slut (t.ex. 48 h utan detektion) | Eventdriven | Ingår i eventtaket |
| NOTAM-korrelation (ny matchning) | Eventdriven | Ingår i eventtaket |
| EW-signatur / störarklass (enbart grov klass, se 5.7) | Bara tillsammans med en lokalisering, aldrig som eget larm | Ingår i eventtaket |

**Föreslagna tak:**

- **Fas 0 (default, nu):** bara dry-run / utkast. Ingen publicering.
- **Fas 1:** manuell godkännande från kön. Inget automatiskt utskick.
- **Fas 2 (gratis kanaler):** max **4 eventinlägg/dygn** + 1 digest. Minst **20 minuter** mellan publiceringar. Cooldown **6 timmar** per geografiskt kluster (samma H3-cell på den resolution plattformen redan använder, default 5 i `config.example.yaml`, eller ~50 km), om inte konfidensen stiger med minst 0,15 eller typen är "störning upphörde".
- **Fas 3 (om X aktiveras senare):** samma tak, men de första 14 dagarna max **1–2 inlägg/dygn** och bara efter att kontot har komplett bio, bild, Automated-märke, telefonverifiering och några manuella poster. Aldrig burst.

Trösklar (förslag, ska vara konfigurerbara):

- Lokalisering: `confidence >= 0,65` och minst *N* påverkade plattformar (t.ex. 8 flyg eller 8 flyg+fartyg) med godtagbar geometri.
- Digest: även "inga detektioner senaste 24 h" är ett giltigt inlägg (tyst period som signal).
- Inga dubbletter av samma `event_id` / `localization_id` + typ.

### 5.2 Mallar (svenska + engelska, text-first)

Håll dig till **280 tecken** om X används (längre inlägg kan kräva X Premium — **inte verifierat i detalj mot officiell docs i den här sessionen**; anta 280). Unika fält i varje post. Inga @omnämnanden, inga URL:er i X-versionen. Samma fakta kan användas på Bluesky/Mastodon med ev. länk till lokal export eller en senare publik sida — men duplicera inte *identisk* text till flera *X*-konton.

Tider skrivs alltid med zonetikett, t.ex. `14:20 Europe/Stockholm`.

**Lokalisering (text + ev. karta):**

```
GNSS-störning misstänks kring 56,12°N 15,31°E (s. Östersjön).
Konfidens 0,78 (12 flyg, 3 fartyg, OK geometri).
Pågår sedan 14:20 Europe/Stockholm 30 nov.
Ej bekräftad källa. Automatisk detektion.
#GNSS #GPSjamming #Östersjön
```

```
Suspected GNSS interference near 56.12N 15.31E (s. Baltic).
Confidence 0.78 (12 aircraft, 3 vessels, OK geometry).
Ongoing since 14:20 Europe/Stockholm 30 Nov.
Unconfirmed source. Automated detection.
#GNSS #GPSjamming #Baltic
```

Om både SV och EN inte ryms i ett 280-tecken-inlägg: publicera **svenska som huvudpost** och ev. en *separat* engelsk post bara om dygnstaket tillåter, *eller* en kort tvåspråkig variant:

```
GNSS-störning / interference ~56,12°N 15,31°E.
Konfidens/confidence 0,78 (12 ac, 3 ves).
Sedan/since 14:20 Europe/Stockholm.
Ej bekräftad källa / unconfirmed.
#GNSS #GPSjamming
```

**Tyst period:**

```
Tyst period: 48 h utan detekterad GNSS-störning i bevakningsområdet
(södra Skandinavien/Östersjön) t.o.m. 14:00 Europe/Stockholm 30 nov 2026.
Automatiskt meddelande.
#GNSS #GPSjamming
```

**NOTAM-korrelation (utan länk, NOTAM-id i texten):**

```
Detektion kring 56,1°N 15,3°E sammanfaller i tid/yta med NOTAM A1234/26
(GPS unreliable, enligt publik källa).
Konfidens 0,81. Korrelation ≠ kausalitet.
#GNSS #NOTAM #GPSjamming
```

**Störarklass (försiktig, ingen nationalitet eller operatör):**

```
Lokalisering 56,12°N 15,31°E, konfidens 0,78.
Geometri mer förenlig med sjöbaserad än landbaserad källa (metod i docs).
Klassificeringen är osäker och inte en identifiering av aktör.
#GNSS #GPSjamming
```

Kartvariant: samma text, plus en lokalt renderad PNG (se 5.3). Alt-text/metadata: kort beskrivning + OSM-attribution om OSM-data använts.

### 5.3 Kartbild, fria verktyg och OSM:s tile-policy

Kartan ska renderas **helt lokalt** på datorn i Fotskäl, utan betaltjänster.

**Använd inte** `tile.openstreetmap.org` som bakgrund i en automatisk bot som tar fram många statiska kartor. [OSM Tile Usage Policy](https://operations.osmfoundation.org/policies/tiles/) (hämtad 30 nov 2026) förbjuder bulk-/förhandshämtning och *offline use* mot de donationfinansierade tile-servrarna, kräver unik `User-Agent`, cache enligt headers (minst 7 dagar om headers inte kan läsas), och synlig licensattribution. En headless renderer som hämtar tiles för varje händelse riskerar att bryta policyn och bli blockerad.

**Rekommenderad metod:**

- `matplotlib` (ev. `cartopy` / `geopandas`) med **lokal vektorbas** som redan är tillåten att använda offline: Natural Earth, eller ett *engångsuttag* av OSM-vektor från t.ex. Geofabrik som lagras lokalt under `data/` (redan gitignoreras).
- Rita flyg/fartyg som påverkats, osäkerhetsellips/konfidens, ev. H3-celler.
- Om OSM-data används: synlig attribution på bilden, typiskt `© OpenStreetMap contributors`, i enlighet med [Attribution Guidelines](https://osmfoundation.org/wiki/Licence/Attribution_Guidelines) och [openstreetmap.org/copyright](https://www.openstreetmap.org/copyright).
- Exportera PNG ≤ 5 MB, rimlig bredd (t.ex. 1200×800). Spara under `data/xbot/maps/`.

Bibliotek som `staticmap` som default hämtar OSM-tiles är **olämpliga** i den här boten om de pekar på `tile.openstreetmap.org`.

### 5.4 Hashtags

Få, ämnesrelevanta, samma uppsättning över tid. Inte trend-kupp.

Förslag: `#GNSS` `#GPSjamming` och vid behov `#Östersjön` / `#Baltic` eller `#NOTAM`. Svenska tillägg som `#GPSStörning` kan användas sparsamt. Undvik politiska eller konflikt-hashtaggar. Max tre per inlägg.

### 5.5 Dedup och cooldown

I SQLite (samma fil som övriga plattformen, `data/stv.sqlite`):

- `xbot_outbox(id, created_at, channel, event_id, kind, cluster_key, confidence, text_sv, text_en, media_path, content_hash, status, approved_at, published_at, external_id, error)`
- Status: `draft` → `approved` | `rejected` | `suppressed` → `sent` | `failed`
- `content_hash` över normaliserad text (utan tidsstämpelns sekunder om man vill tillåta uppdateringar) för att fånga dubbletter.
- `cluster_key` t.ex. H3-index + `kind`.
- Cooldown och dygnstak tillämpas *innan* status går till `approved` i autoläge, och som varning i manuellt läge.
- Misslyckade sändningar: exponentiell backoff, aldrig tyst retry-loop som skapar dubbletter (idempotensnyckel = `outbox.id`). HTTP 403 "duplicate content" ska markeras som redan skickad, inte försökas om.

### 5.6 Kontosäkerhet — checklista (inför en ev. senare start)

**Gör inte detta nu.** När Joel själv vill:

- [ ] Separat botkonto, inte hans personliga huvudkonto som poster-identitet.
- [ ] Personligt operatörskonto kopplat som *managing account*; Automated-märke påslaget.
- [ ] Bio på svenska och engelska: att det är en bot, vad den gör, vem som driver den, att detektioner är obekräftade, ev. länk till det här GitHub-repot (länk i *bio* är bättre än i varje inlägg).
- [ ] Profilbild och banner som inte imiterar en myndighet (inte Försvarsmakten, inte "officiell Störningsverket" och inte imitera auonssons ARA). Föreslå tydlig "community / öppen källkod / automatisk detektion".
- [ ] Telefonnummer verifierat; ev. vänta några dagar med enstaka manuella poster innan API-publicering.
- [ ] Inga köpta följare, ingen massföljning, inga auto-likes, inga DM, inga svar.
- [ ] Bara officiell API, från den här koden, från datorn i Fotskäl.
- [ ] Hemligheter i miljövariabler eller en ACL-skyddad fil utanför git (`.env` är redan i `.gitignore`).
- [ ] Spending limit = 0 i Developer Console tills ett medvetet beslut fattas.
- [ ] Dry-run i veckor; jämför utkast med kartan i den lokala dashboarden.
- [ ] Logga varje utskick lokalt (statuskod, post-id, kostnadsuppskattning).
- [ ] Opt-out-lista även om boten inte svarar (blockera ev. felaktig interaktion).
- [ ] Ingen webbläsarstyrning av x.com, ingen inofficiell "growth"-tjänst.

### 5.7 Språk för EW-flaggor

Automatiska "signaturträffar" mot dokumenterade störningsfall är metodiskt osäkra och politiskt känsliga. **Publicera aldrig automatiskt påståenden om stat, förband, fartyg namn eller uppsåt.** Högst: grov *källklass* (sjö / land / luft) baserad på geometri, med tydlig osäkerhet och hänvisning till metoddokumentation. Nationalitet eller "rysk EW" ska inte ingå i automatiska mallar. Sådant, om det alls ska sägas, är Joels manuella bedömning.

---

## 6. Implementation på Windows i Fotskäl

Allt körs lokalt, ingen molnprenumeration, ingen systemd. Befintlig design i repot passar: SQLite i `data/stv.sqlite`, dashboard `127.0.0.1:8000`, `.env` gitignorerad.

### 6.1 Modul

```
src/storningsverket/xbot/
  __init__.py
  compose.py      # mallar, 280-tecken-räkning, hashtags
  queue.py        # SQLite-kö, dedup, cooldown, tak
  render_map.py   # lokal matplotlib-karta
  publishers/
    base.py       # gemensamt gränssnitt
    dry_run.py    # default: skriv draft-filer
    x_api.py      # POST /2/media/upload + POST /2/tweets (avstängd default)
    bsky.py       # AT Protocol
    mastodon.py   # POST /api/v1/statuses
  cli.py          # python -m storningsverket.xbot ...
```

Körning via redan planerat CLI, t.ex. `python -m storningsverket.xbot drain`. HTTP-klient: **`httpx`** (redan i `pyproject.toml`). Officiell `xdk` kan läggas som *optional extra* senare; **tweepy behövs inte**. Om någon föredrar tweepy: det är tredjepart och måste verifieras mot v2 media + pay-per-use vid implementationstillfället — förstahandsvalet är `httpx` eller officiell `xdk` ([PyPI: xdk](https://pypi.org/project/xdk/), [docs](https://docs.x.com/xdks/python/overview.md)).

### 6.2 Config och hemligheter

Föreslagna nycklar i `config.yaml` (inte implementerade i den här milstolpen):

```yaml
xbot:
  enabled: false          # huvudströmbrytare
  dry_run: true           # default alltid true
  timezone: Europe/Stockholm
  max_event_posts_per_day: 4
  digest_hour_local: 7
  min_confidence: 0.65
  cluster_cooldown_hours: 6
  channels:
    draft_dir: data/xbot/drafts
    x: false
    bluesky: false
    mastodon: false
```

Miljövariabler (aldrig i git):

- `STV_XBOT_LIVE=0`  # måste vara 1 för riktiga utskick
- X: `STV_X_CLIENT_ID`, `STV_X_CLIENT_SECRET`, `STV_X_ACCESS_TOKEN`, `STV_X_REFRESH_TOKEN` och/eller OAuth 1.0a `STV_X_API_KEY`, `STV_X_API_SECRET`, `STV_X_ACCESS_TOKEN_SECRET`
- Bluesky: `STV_BSKY_HANDLE`, `STV_BSKY_APP_PASSWORD`
- Mastodon: `STV_MASTODON_BASE`, `STV_MASTODON_TOKEN`

Windows: använd användarens miljövariabler eller en ACL-låst `.env` i användarprofilen. Inte systemets öppna PATH-dialog med tokens i skärmdump.

### 6.3 Start och stopp på Windows

- Vanligast: **Aktivitetsövervakaren (Task Scheduler)** — en uppgift var 5:e minut som kör `py -m storningsverket.xbot drain` i projektets venv, bara om datorn är igång (plattformen är ju lokal).
- Alternativ: en alltid-öppen PowerShell som kör drain i en loop, eller en Windows-tjänst via NSSM *om* Joel vill — inte nödvändigt.
- Stopp: inaktivera schemaläggningen, eller sätt `xbot.enabled: false` / `STV_XBOT_LIVE=0`. Dry-run gör att en glömd scheduler inte publicerar.
- Ingen cloud-cron, ingen Raspberry Pi, ingen webhook från internet krävs.

---

## 7. Steg-för-steg när Joel senare vill sätta upp publicering

Gör **inte** stegen nu. Ordning som minimerar risk och kostnad:

1. Låt plattformen samla händelser lokalt och ta fram utkast i dry-run i minst någon vecka. Granska mallar, kartor, falska larm och tak.
2. Bestäm kanaler. **Rekommendation:** börja med Bluesky (gratis API) och behåll X-utkast för manuell klistring. Mastodon valfritt.
3. Om Bluesky: skapa ett tydligt botmärkt konto för hand, app-lösenord, bio, testa *en* manuell API-post i en dev-flagga, sedan låg autokadens.
4. Om X överhuvudtaget:
   1. Läs [Automation Rules](https://help.x.com/en/rules-and-policies/x-automation), [Automated account label](https://help.x.com/en/using-x/automated-account-label), [Developer Guidelines](https://docs.x.com/developer-guidelines.md) och [prislistan](https://docs.x.com/x-api/getting-started/pricing.md) på nytt (de kan ha ändrats).
   2. Skapa botkontot och koppla Automated-märket till Joels mänskliga konto. Fyll bio. Verifiera telefon. Posta 2–3 manuella, unika inlägg över flera dagar.
   3. Skapa developer-konto och app på [console.x.com](https://console.x.com). Beskriv användningen ärligt. Spara nycklar offline. Sätt spending limit till 0.
   4. Om målet är 0 USD: stanna vid manuell publicering från `data/xbot/drafts/`, eller utred Public Utility med öppna ögon. Aktivera inte auto-recharge "för att testa".
   5. Om pay-per-use medvetet väljs senare: köp minsta kreditbelopp, behåll spending limit lågt, använd mallar *utan URL*, börja med 1 inlägg/dygn, OAuth med minsta scopes, dry-run av tills en godkänd post gått runt.
5. Övervaka avvisningar, 403/429, dubbletter och klagomål. Vid lock-out: stoppa schemaläggningen, publicera inte från annan kanal som identisk kopia i panik, och åtgärda orsaken.

---

## 8. Källor och verifieringsluckor

### Officiella källor, hämtade 30 november 2026

- [X API pay-per-usage pricing and credits](https://docs.x.com/x-api/getting-started/pricing.md)
- [Free credit incentives](https://docs.x.com/x-api/getting-started/free-credits.md)
- [X API changelog](https://docs.x.com/changelog.md) (bl.a. 6 feb 2026 pay-per-use, 23 feb 2026 LLM-spam / summoned replies, 2 okt 2026 free-credit incentives)
- [X API Rate Limits](https://docs.x.com/x-api/fundamentals/rate-limits.md)
- [Create or Edit Post (`POST /2/tweets`)](https://docs.x.com/x-api/posts/create-post.md)
- [Upload Media](https://docs.x.com/x-api/media/upload-media.md) och [Media introduction](https://docs.x.com/x-api/media/introduction.md)
- [Getting Access](https://docs.x.com/x-api/getting-started/getting-access.md)
- [OAuth 2.0 Authorization Code Flow with PKCE](https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code.md)
- [OAuth 1.0a](https://docs.x.com/fundamentals/authentication/oauth-1-0a/overview.md)
- [Developer Guidelines](https://docs.x.com/developer-guidelines.md)
- [Python XDK](https://docs.x.com/xdks/python/overview.md)
- [OSM Tile Usage Policy](https://operations.osmfoundation.org/policies/tiles/)
- [OSM attribution guidelines](https://osmfoundation.org/wiki/Licence/Attribution_Guidelines)
- [Bluesky / AT Protocol: create post](https://atproto.com/blog/create-post)
- [Bluesky rate limits (docs i bluesky-social/bsky-docs)](https://github.com/bluesky-social/bsky-docs/blob/main/docs/advanced-guides/rate-limits.md)
- [Mastodon rate limits](https://docs.joinmastodon.org/api/rate-limits/) och [statuses API](https://docs.joinmastodon.org/methods/statuses/)

### Officiella sidor som inte kunde hämtas i den här sessionen

- [help.x.com — Automation rules](https://help.x.com/en/rules-and-policies/x-automation) — HTTP 403 (Cloudflare). Innehåll återgett via Developer Guidelines.
- [help.x.com — Automated account label](https://help.x.com/en/using-x/automated-account-label) — samma hinder. Aktiveringsstegen är därför **inte live-verifierade**.
- [help.x.com — Understanding X limits](https://help.x.com/en/rules-and-policies/x-limits) — samma hinder. Dygnstak för vanliga/overifierade konton är **inte officiellt verifierade**.
- [devcommunity.x.com-inlägg om pay-per-use-lanseringen](https://devcommunity.x.com/t/announcing-the-launch-of-x-api-pay-per-use-pricing/256476) — HTTP 403. Citerat via officiell changelog.
- Wayback Machine (`web.archive.org`) svarade med TLS-fel, så arkiverade hjälptexter kunde inte användas som fallback.

### Övrigt overifierat eller osäkert

- Exakt avvecklingsdatum för legacy Basic/Pro (tredjepartspåståenden juni/september 2026) — saknas i officiell changelog som lästes här.
- Om mediauppladdning förblir obesegraderad i pay-per-use (saknas i prislistan idag, men priser kan ändras).
- Exakt process och sannolikhet för Public Utility-godkännande.
- Eventuell 2026-ändring av teckengränsen 280 / långa inlägg för Premium.
- Om utkastlänkar (`drafts` i X-appen) kan skapas via ett fritt API — **hittades inte** som ett gratissätt; den lokala draft-mappen är den tillförlitliga motsvarigheten.

Den här filen skapar inget konto, köper inga krediter och skickar inga inlägg. Den är ett underlag för ett senare, medvetet beslut.


## Dagsrapporten som underlag

Sedan v0.2 skriver STV en öppen dagsrapport med en färdig posttext på högst 300 tecken (`data/reports/<dag>/bluesky-<dag>.txt`), se [daily-report.md](daily-report.md). Den kan användas som underlag för en framtida bot på Bluesky eller X, men STV postar ingenting själv och inget konto har skapats.

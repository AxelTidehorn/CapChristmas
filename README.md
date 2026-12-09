# MEDELTOMTEN (prototyp)
Koden: `backend/pipeline.py` (logiken), `backend/app.py` (API), `backend/static/index.html` (UI).

## Kör
```bash
pip install -r backend/requirements.txt
export OPENAI_API_KEY=sk-...          # valfritt: OPENAI_VISION_MODEL, OPENAI_IMAGE_MODEL, OPENAI_REASONING_EFFORT, OPENAI_ANALYSIS_PASSES (standard 3), DRAWING_MEDIUM (standard: tusch)
cd backend && uvicorn app:app --port 8000
```
Öppna http://127.0.0.1:8000 → ladda upp teckningar → Analysera → "Avslöja".

## Hur det funkar (ALGO_VERSION 2.1)
1. Varje importerad teckning analyseras av en vision-modell via Responses API med ett fast strict JSON-schema (`backend/features.py`, 52 fält med mätpunkter, 3 oberoende pass per bild → median/typvärde, tal 0–100: proportioner, mössa, ansikte, ögon, näsa, skägg, färger, extras).
2. Statistisk profil: medel för tal, typvärde för kategorier, majoritet för ja/nej.
3. Bildprompt byggs deterministiskt ur profilen → GPT Image genererar `average_ai.png`.
4. `average_ai.png` analyseras med exakt samma schema och anrop. Den analysen är referensen.
5. Kvalitetskontroll: avståndet mellan profilen och analysen av bilden (`qc`, tröskel `AVG_MAX_PROFILE_DISTANCE`, okalibrerad) flaggar en bild som avviker. Arrangören kan **generera om** bilden (deltagaranalyserna återanvänds) och sedan **låsa** referensen. Ingen ranking lämnar servern före låsning.
6. Distans per deltagare = viktat medel (0–1) av fältavstånd mot referensen; närliggande kategorier (t.ex. rosa/röd) får delkredit. Lägst vinner. Exakt lika distans ger delad placering (1,1,3 …). Vikter och delkredit ligger i `features.py`.
Pixelmedelbilden (`average_pixel.png`) är bara diagnostik.

Allt sparas i `data/result.json`: modeller, prompt-/algoritmversion, profil, fördelningar, genereringsprompt, referensanalysen, alla deltagaranalyser och distanser. Deltagaranalyser cachas på bildhash+modell+promptversion, så en omkörning ger samma analyser. Bildgenereringen är inte deterministisk, men rankingen är en ren funktion av de sparade analyserna.

Kod: `services/openai_service.py` (all OpenAI-kontakt, modeller via env: `OPENAI_VISION_MODEL`, `OPENAI_IMAGE_MODEL`, `OPENAI_IMAGE_SIZE`, `OPENAI_IMAGE_QUALITY`, `OPENAI_REASONING_EFFORT` (ingen temperature skickas)), `features.py` (schema, profil, distans, prompt), `pipeline.py`, `diagnostics.py`.

## Show (`/show`)
Projektorvy som bara läser det **låsta** resultatet (`/api/show`). Tillståndet ligger på servern (i minnet, nollställs vid omstart) och vyn pollar var 0,7 s, så omladdning är säker.

Faser: standby (bara titel) → composite → **profil** → identify → narrowing → **reveal → topp 5 → mest avvikande → galleri**.
- **Profil** visar Genomsnittstomten bredvid fördelningen bakom den: stapel per kategori (utsnitt, mössans riktning, näsform, uttryck, säck, glasögon: andel av bidragen, det som valdes fetmarkerat) och spridning för tal (mössans storlek, skäggets längd, skicklighet, färgläggning: mittersta hälften, min–max och medelvärde). Fasen är manuell. Servern skickar bara fördelningen, aldrig något om enskilda bidrag.
- Identify och narrowing går på timer och kan pausas; composite går på timer men stannar i profilen. **Från profilen och från avslöjandet och framåt byter du steg själv.** Genomsnittstomten står kvar i alla vyer efter avslöjandet.
- Styrning: knapparna på `/` (Start, Bakåt, Nästa, Pausa, Fortsätt, Spela om, Återställ, visar aktuell fas) eller tangenter i `/show`-fönstret: mellanslag/→ nästa, ← bakåt, P paus. Återställ finns inte på tangentbordet.
- Composite: teckningarna dyker upp som ett rutnät (kontaktark) med en skanlinje, tiles flyger in mot mitten och Genomsnittstomten (AI) tonas in. Allt är en ren funktion av tiden, så paus, bakåt och omladdning fungerar. Rutnätet använder miniatyrer (`/api/thumbs/{id}`, 320 px).
- Matchning: under identify och narrowing visas en röd **NO MATCH** som pulsar mjukt per bild (inget hårt blink, minst 0,35 s per bild); vid avslöjandet visas ett grönt **MATCH** med grön glöd på vinnaren. NO MATCH är teater och ingen mätning: samma teckning som senare vinner visas också med NO MATCH tidigare, eftersom vinnaren annars skulle avslöjas i förtid.
- Servern skickar inte kandidater, vinnare, topp 5, mest avvikande eller full ranking före respektive steg. Kandidater visas i fast pseudoslumpordning.
- Ingen stroboskopeffekt; `prefers-reduced-motion` stänger av animationerna. Inget ljud.
- Begränsningar: identify tar `n*0,35` s (6–28 s); testad bara i Chromium på 1600×900 med 5 och 15 bilder; galleriet är inte testat med 75 bilder.

Data (uppladdningar, genomsnittsbild, resultat) ligger i `data/` (gitignored); "Radera allt" tömmer den.
Test: `cd backend && python -m pytest` (mockar, ingen nyckel). Riktiga API-tester och vad som är verifierat: se `docs/VERIFICATION.md`. Nästa steg för registrering/normalisering: `docs/NEXT_STEPS.md`.

## Begränsningar
- Egenskaperna är modellbedömningar; analysen cachas men en ny bild/modell kan ge andra värden.
- **Mall och registrering:** `/print` ger en svartvit A4 (liggande) med två kort att klippa isär, vart och ett med klassisk ram, fyra registreringscirklar (fyra koncentriska cirklar; övre vänstra har extra ringar och är ankare för rotationen) och en namnruta. Fotot rättas med homografi (`backend/imaging/`), rityta och namnlapp klipps ut; alla fyra cirklar måste hittas, annars pekar admin ut de fyra hörnen manuellt. Bara ritytan (innanför ramen) skickas till OpenAI och analyseras; namnrutan och resten av kortet lämnar aldrig servern. Hela rättade kortet med det handskrivna namnet visas bara för vinnaren vid avslöjandet (`/api/cards/{id}`, 404 före avslöjandet och för alla andra), så inga namn behöver skrivas in. Kryssrutan "testläge" laddar färdiga teckningar utan mall.
- Verifierat endast med syntetiska, perspektivförvrängda ark (rotation 0/90/180°, lutning) och en webbläsartest av admin. Inte provat med riktig utskrift/mobilfoto; `MAX_ERR_MM` är ej kalibrerad. Ljusnormalisering saknas.
- Rankingen skickas till webbläsaren först när "Avslöja" klickas, men servern låser inte ut den (ingen separat projektorvy än).

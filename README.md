# MEDELTOMTEN (prototyp)
Koden: `backend/pipeline.py` (logiken), `backend/app.py` (API), `backend/static/index.html` (UI).

## Kör
```bash
pip install -r backend/requirements.txt
export OPENAI_API_KEY=sk-...          # valfritt: OPENAI_VISION_MODEL, OPENAI_IMAGE_MODEL, OPENAI_REASONING_EFFORT
cd backend && uvicorn app:app --port 8000
```
Öppna http://127.0.0.1:8000 → ladda upp teckningar → Analysera → "Avslöja".

## Hur det funkar (ALGO_VERSION 2.1)
1. Varje importerad teckning analyseras av en vision-modell via Responses API med ett fast strict JSON-schema (`backend/features.py`, 25 fält, tal 0–100: proportioner, mössa, ansikte, ögon, näsa, skägg, färger, extras).
2. Statistisk profil: medel för tal, typvärde för kategorier, majoritet för ja/nej.
3. Bildprompt byggs deterministiskt ur profilen → GPT Image genererar `average_ai.png`.
4. `average_ai.png` analyseras med exakt samma schema och anrop. Den analysen är referensen.
5. Kvalitetskontroll: avståndet mellan profilen och analysen av bilden (`qc`, tröskel `AVG_MAX_PROFILE_DISTANCE`, okalibrerad) flaggar en bild som avviker. Arrangören kan **generera om** bilden (deltagaranalyserna återanvänds) och sedan **låsa** referensen. Ingen ranking lämnar servern före låsning.
6. Distans per deltagare = viktat medel (0–1) av fältavstånd mot referensen; närliggande kategorier (t.ex. rosa/röd) får delkredit. Lägst vinner. Exakt lika distans ger delad placering (1,1,3 …). Vikter och delkredit ligger i `features.py`.
Pixelmedelbilden (`average_pixel.png`) är bara diagnostik.

Allt sparas i `data/result.json`: modeller, prompt-/algoritmversion, profil, fördelningar, genereringsprompt, referensanalysen, alla deltagaranalyser och distanser. Deltagaranalyser cachas på bildhash+modell+promptversion, så en omkörning ger samma analyser. Bildgenereringen är inte deterministisk, men rankingen är en ren funktion av de sparade analyserna.

Kod: `services/openai_service.py` (all OpenAI-kontakt, modeller via env: `OPENAI_VISION_MODEL`, `OPENAI_IMAGE_MODEL`, `OPENAI_IMAGE_SIZE`, `OPENAI_IMAGE_QUALITY`, `OPENAI_REASONING_EFFORT` (ingen temperature skickas)), `features.py` (schema, profil, distans, prompt), `pipeline.py`, `diagnostics.py`.

Data (uppladdningar, genomsnittsbild, resultat) ligger i `data/` (gitignored); "Radera allt" tömmer den.
Test: `cd backend && python -m pytest` (mockar, ingen nyckel). Riktiga API-tester och vad som är verifierat: se `docs/VERIFICATION.md`. Nästa steg för registrering/normalisering: `docs/NEXT_STEPS.md`.

## Begränsningar
- Egenskaperna är modellbedömningar; analysen cachas men en ny bild/modell kan ge andra värden.
- Ingen ArUco-mall/perspektivrättning (specen i `docs/`): foton skickas som de är. Bra ljus och rakt uppifrån rekommenderas.
- Rankingen skickas till webbläsaren först när "Avslöja" klickas, men servern låser inte ut den (ingen separat projektorvy än).

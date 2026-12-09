# MEDELTOMTEN (prototyp)
Koden: `backend/pipeline.py` (logiken), `backend/app.py` (API), `backend/static/index.html` (UI).

## Kör
```bash
pip install -r backend/requirements.txt
export OPENAI_API_KEY=sk-...          # valfritt: OPENAI_VISION_MODEL, OPENAI_IMAGE_MODEL
cd backend && uvicorn app:app --port 8000
```
Öppna http://127.0.0.1:8000 → ladda upp teckningar → Analysera → "Avslöja".

## Hur det funkar (ALGO_VERSION 2.0)
1. Varje importerad teckning analyseras av en vision-modell via Responses API med ett fast strict JSON-schema (`backend/features.py`, 25 fält: proportioner, mössa, ansikte, ögon, näsa, skägg, färger, extras).
2. Statistisk profil: medel för tal, typvärde för kategorier, majoritet för ja/nej.
3. Bildprompt byggs deterministiskt ur profilen → GPT Image genererar `average_ai.png`.
4. `average_ai.png` analyseras med exakt samma schema och anrop. Den analysen är referensen.
5. Distans per deltagare = viktat medel (0–1) av fältavstånd mot referensen. Lägst vinner, id är tie-break. Vikterna ligger i `FIELDS`.
Pixelmedelbilden (`average_pixel.png`) är bara diagnostik.

Allt sparas i `data/result.json`: modeller, prompt-/algoritmversion, profil, fördelningar, genereringsprompt, referensanalysen, alla deltagaranalyser och distanser. Deltagaranalyser cachas på bildhash+modell+promptversion, så en omkörning ger samma analyser. Bildgenereringen är inte deterministisk, men rankingen är en ren funktion av de sparade analyserna.

Kod: `services/openai_service.py` (all OpenAI-kontakt, modeller via env: `OPENAI_VISION_MODEL`, `OPENAI_IMAGE_MODEL`, `OPENAI_IMAGE_SIZE`, `OPENAI_IMAGE_QUALITY`, `OPENAI_TEMPERATURE`), `features.py` (schema, profil, distans, prompt), `pipeline.py`, `diagnostics.py`.

Data (uppladdningar, genomsnittsbild, resultat) ligger i `data/` (gitignored); "Radera allt" tömmer den.
Test: `cd backend && python -m pytest` (fejkad OpenAI-klient, ingen nyckel behövs).

## Begränsningar
- Egenskaperna är modellbedömningar; analysen cachas men en ny bild/modell kan ge andra värden.
- Ingen ArUco-mall/perspektivrättning (specen i `docs/`): foton skickas som de är. Bra ljus och rakt uppifrån rekommenderas.
- Rankingen skickas till webbläsaren först när "Avslöja" klickas, men servern låser inte ut den (ingen separat projektorvy än).

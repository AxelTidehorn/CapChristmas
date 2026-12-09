# MEDELTOMTEN (prototyp)

Pipeline: alla teckningar → **Genomsnittstomte-bild** (OpenAI) → varje teckning matchas mot den bilden → ranking.
Koden: `backend/pipeline.py` (logiken), `backend/app.py` (API), `backend/static/index.html` (UI).

## Kör
```bash
pip install -r backend/requirements.txt
export OPENAI_API_KEY=sk-...          # valfritt: OPENAI_VISION_MODEL, OPENAI_IMAGE_MODEL
cd backend && uvicorn app:app --port 8000
```
Öppna http://127.0.0.1:8000 → ladda upp teckningar → Analysera → "Avslöja".

## Hur det funkar
1. Bildmodellen beskriver varje teckning (form, färger, näsa, skägg, mössa, ansiktsplacering).
2. En textmodell sammanfattar beskrivningarna till en konsensus-prompt; `images.edit` får prompten + upp till 16 jämnt spridda teckningar som referens och ritar Genomsnittstomten.
3. Varje teckning jämförs mot Genomsnittstomten av en visionmodell (7 delpoäng 0–100, temp 0). Likhet = medel; ranking sorteras på den, id är tie-break.

Data (uppladdningar, genomsnittsbild, resultat) ligger i `data/` (gitignored); "Radera allt" tömmer den.
Test: `cd backend && python -m pytest` (fejkad OpenAI-klient, ingen nyckel behövs).

## Begränsningar
- Poängen är en modellbedömning, inte en deterministisk mätning; körs om kan den skilja några poäng.
- Ingen ArUco-mall/perspektivrättning (specen i `docs/`): foton skickas som de är. Bra ljus och rakt uppifrån rekommenderas.
- Rankingen skickas till webbläsaren först när "Avslöja" klickas, men servern låser inte ut den (ingen separat projektorvy än).

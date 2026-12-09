# Verifieringsstatus (ALGO_VERSION 2.1)

Uppdateras efter varje körning. Senast uppdaterad efter live-test 1–3 och en rökkörning på 5 bilder.

## Testat med mockar (`cd backend && python -m pytest`, 13 passerar, 4 live-tester hoppas över)
Verifierar vår logik, inte OpenAI-modellernas beteende:
- Modellkonfiguration: standardvärden `gpt-6.2-sol` / `gpt-image-2.6-sunburst`, byte via env, `reasoning: {effort: low}`, ingen `temperature` i anropet.
- Schema (strict) skickas, modellsvar valideras, ett omförsök vid ogiltigt svar.
- Profil, distans (symmetri, delkredit för närliggande kategorier), delad placering vid exakt lika distans.
- Referensen är analysen av den genererade bilden (inte profilen); ranking är ren funktion av sparade analyser.
- Kvalitetskontroll flaggar avvikelse och pekar ut fälten; omgenerering återanvänder deltagaranalyser; ranking ges inte ut före låsning; låst resultat kan inte genereras om.
- Förbrukningsräknare (tokens) summeras från `usage` i svaren.

## Verifierat med riktiga API-anrop
- Modellerna `gpt-6.2-sol` och `gpt-image-2.6-sunburst` finns på kontot. Responses-anropet (strict json_schema, `reasoning: low`, ingen temperature), `images.generate` (b64_json) och `usage`-räkningen fungerar.
- Analys av samma bild två gånger: distans 0.0003 (ett fält, 45 mot 46). Bara en bild testad.
- Rökkörning, 5 bilder (4 clipart/stockbilder + 1 färgpennsteckning; inte riktiga deltagare): hela kedjan draft → lås → ranking fungerar. 6 analysanrop (10 942 in / 1 323 ut tokens) + 1 bildgenerering (175 in / 1 449 ut), ca 33 s. QC-avvikelse 0.117 (under 0.25).
- Iakttagelse: den genererade bilden fick mörk bakgrund med sken trots "plain white paper" och blev mer polerad än en handteckning. Analysen flaggade då `has_background`. Prompten behöver skärpas innan vi litar på referensen.

## Fortfarande ej verifierat
- Fullkörning på 10–15 **riktiga** deltagarteckningar (`test_live_4`), kostnad i USD (priser saknas), tröskel och vikter (0.25 och viktningen är gissningar).
- `figure_height` föll från 76 (profil) till 9 (bild) i det syntetiska test 2, men låg rimligt i rökkörningen (60 → 95). Spridningen mellan profil och bild är större än jag vill för storleksfälten.

## Så kör du verifieringen
```bash
export OPENAI_API_KEY=sk-...
export LIVE_DRAWINGS_DIR=/sökväg/till/10-15/riktiga/teckningar
export OPENAI_PRICE_VISION_IN=.. OPENAI_PRICE_VISION_OUT=.. OPENAI_PRICE_IMAGE_IN=.. OPENAI_PRICE_IMAGE_OUT=..   # USD per miljon tokens
cd backend && python -m pytest tests/test_live.py -s
```
Testerna: (1) ett analysanrop, (2) en generering + analys av den genererade bilden + kvalitetskontroll, (3) samma bild analyserad två gånger (repeterbarhet), (4) fullkörning på riktiga teckningar med låsning och rankingkontroll. Rapport: `data/live_report.json` med faktiska tokens, uppskattad kostnad (kräver priserna ovan, annars bara tokens), avvikelse mot profilen, spridning i distans och antal delade placeringar. Klistra in resultatet här så kalibrerar vi tröskel och vikter.

Testbilden i (1)–(3) är en syntetisk streckteckning som bara testar API-flödet. Den ersätter inte test (4) på riktiga teckningar.

# Verifieringsstatus (ALGO_VERSION 2.1)

Uppdateras efter varje körning. Senast uppdaterad: kodändringarna ovan, **inga riktiga API-anrop gjorda än** (ingen `OPENAI_API_KEY` i utvecklingssessionen).

## Testat med mockar (`cd backend && python -m pytest`, 13 passerar, 4 live-tester hoppas över)
Verifierar vår logik, inte OpenAI-modellernas beteende:
- Modellkonfiguration: standardvärden `gpt-6.2-sol` / `gpt-image-2.6-sunburst`, byte via env, `reasoning: {effort: low}`, ingen `temperature` i anropet.
- Schema (strict) skickas, modellsvar valideras, ett omförsök vid ogiltigt svar.
- Profil, distans (symmetri, delkredit för närliggande kategorier), delad placering vid exakt lika distans.
- Referensen är analysen av den genererade bilden (inte profilen); ranking är ren funktion av sparade analyser.
- Kvalitetskontroll flaggar avvikelse och pekar ut fälten; omgenerering återanvänder deltagaranalyser; ranking ges inte ut före låsning; låst resultat kan inte genereras om.
- Förbrukningsräknare (tokens) summeras från `usage` i svaren.

## Verifierat med riktiga API-anrop
**Inget ännu.** Följande är oprövat och kan misslyckas första gången:
- Att modellnamnen finns och är åtkomliga för kontot.
- Att Responses-anropet (`instructions`, `input_image`, `text.format` json_schema strict, `reasoning.effort`) accepteras av GPT-6.2 med just den formen. Om `usage`-fälten heter annorlunda blir förbrukningsräknaren 0 (tyst).
- Att `images.generate` med `size`, `quality`, `b64_json` stöds av bildmodellen; vissa bildmodeller returnerar URL i stället.
- Att tröskeln `AVG_MAX_PROFILE_DISTANCE=0.25` är rimlig (gissad), och att vikter och delkredit i `features.py` ger bra ranking.
- Hur stabil analysen är för samma bild (mäts av `test_live_3`), kostnad och tidsåtgång.

## Så kör du verifieringen
```bash
export OPENAI_API_KEY=sk-...
export LIVE_DRAWINGS_DIR=/sökväg/till/10-15/riktiga/teckningar
export OPENAI_PRICE_VISION_IN=.. OPENAI_PRICE_VISION_OUT=.. OPENAI_PRICE_IMAGE_IN=.. OPENAI_PRICE_IMAGE_OUT=..   # USD per miljon tokens
cd backend && python -m pytest tests/test_live.py -s
```
Testerna: (1) ett analysanrop, (2) en generering + analys av den genererade bilden + kvalitetskontroll, (3) samma bild analyserad två gånger (repeterbarhet), (4) fullkörning på riktiga teckningar med låsning och rankingkontroll. Rapport: `data/live_report.json` med faktiska tokens, uppskattad kostnad (kräver priserna ovan, annars bara tokens), avvikelse mot profilen, spridning i distans och antal delade placeringar. Klistra in resultatet här så kalibrerar vi tröskel och vikter.

Testbilden i (1)–(3) är en syntetisk streckteckning som bara testar API-flödet. Den ersätter inte test (4) på riktiga teckningar.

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

- Fullkörning, 15 AI-genererade testbilder (`Tomtebilder_15_AI-genererade.zip`, inte riktiga handteckningar), två körningar:
  - Fungerar hela vägen. 16 analysanrop (26 313 in / 3 188 ut tokens) + 1 bildgenerering (172 in / 1 449 ut), ca 35 s per körning. Inga delade placeringar. QC OK båda gånger (0.116 och 0.129).
  - **Vinnaren byter mellan körningarna** eftersom bildgenereringen inte är deterministisk: körning 1 vann `09_dancing_cartoon_santa`, körning 2 `02_classic_santa_sack`. Tre av fem i topp-5 återkom (02, 09, 12). Toppen ligger tätt (0.110–0.168 respektive 0.115–0.145), så en ny Genomsnittstomte kan byta vinnare.
  - Botten är konsekvent och rimlig: `03_simple_childlike_santa`, `07_holding_blank_sign`, `15_lantern`, `04_round_santa_gift` (barnslig stil eller rekvisita som avviker från standardtomten).
  - Den genererade bilden fick mörk bakgrund med sken även här (nu 3 av 3 körningar), trots "plain white paper".

## Genereringsprompten fördjupad (ALGO 2.2, generation-3)
Problem: tre mycket olika underlag (enkla / detaljerade / nisse) gav nästan identiska bilder (polerad färgpenna, armar nedåt). Orsaker och åtgärd:
- Schemat saknade stilaxeln → nya fält (ingår i distansen). **Rättat i ALGO 2.3, se nedan:** första versionen hade `art_style` (medium), vilket är fel eftersom alla deltagare har samma ritmaterial.
- Prompten låste stilen och använde `x/100`-tal som bildmodellen ignorerar → tal blir ord ("tiny … huge", "very short … reaching the belt"), stilen byggs ur stilfälten.
- "No background." gav mörk bakgrund med sken i 3 av 3 körningar → ersatt av uttryckligt "flat plain white paper, no vignette, no glow …" (följer profilens `has_background`).
Efter: samma tre underlag ger tre tydligt olika bilder (barnslig kritteckning med armar uppåt / färgpennstomte / lång nisse), vit bakgrund, pose och proportioner följer profilen. Den "detaljerade" delmängden blev en liten rund tomte med paket, alltså ett medel av en splittrad grupp ger udda resultat.
Två nya fullkörningar (samma 15 bilder, samma deltagaranalyser, bara referensen genererad om): QC OK (0.159 / 0.142), men **vinnaren byter fortfarande** (`09_dancing_cartoon_santa` → `12_santa_with_gift_sack`). Analysen av den genererade bilden är brusig på storleksfälten (`figure_height` bedömdes som 8 i ena körningen, 74 i den andra, för i stort sett samma bild). Bättre prompt löste alltså variationen mellan underlag men inte instabiliteten i referensens analys.

## Medium borttaget som analysaxel (ALGO 2.3, analysis-4, generation-4)
Alla deltagare har samma ritmaterial, så nivån avgörs av skicklighet och tolkning, inte medium. Testfilerna (15 AI-bilder) varierar däremot i medium, vilket är orealistiskt.
- `art_style` borttaget. Nya fält: `skill_level` (0–100, vikt 3) och `stylization` (realistic / cartoon / simplified_iconic / abstract, vikt 2). Analysinstruktionen säger uttryckligen att materialet ska ignoreras.
- Mediet i genereringen är en fast inställning: `DRAWING_MEDIUM` (standard "colored pencils on white paper", **gissat** — sätt det till det material som faktiskt används på festen). Prompten beskriver skicklighet i ord ("a very childlike, naive drawing …" … "a skilled, polished drawing …").
- Live-körning, 15 bilder: de två barnsliga teckningarna får `skill_level` 34 och `simplified_iconic` och hamnar näst sist/sist (0,39 och 0,48). Övriga får 65–88 (i stort sett polerade AI-serietecknade bilder), så skicklighetsskalan är bara prövad i den ena änden. QC OK (0,113).
- Testmaterialet täcker därför inte det verkliga spannet; en testmängd med **samma medium** och kontrollerad variation i skicklighet/tolkning behövs.

## Noggrann analys och detaljerad prompt (ALGO 3.0, analysis-5, generation-5)
Utlöst av testmängd v2 (15 AI-bilder i tusch, `Genomsnittstomten_testbilder_v2.zip`): referensen kom ut i krita (mitt gissade standardmedium) och analysen var för grov.
- **Medium:** `DRAWING_MEDIUM` är nu tusch/marker som standard och beskriver svarta konturer, platt markerfärg och "no pencil/crayon texture". Referensen blev tuschlik.
- **Schemat: 25 → 52 fält** med mätpunkter i beskrivningarna: utsnitt (`body_extent`: helkropp … ansikte), betraktningsvinkel, huvudandel, mössa (storlek relativt huvud, **riktning**, kant, tofs), ögon (stil/storlek/avstånd/bryn), glasögon, uttryck, näsa (form/storlek), skägg (längd med mätpunkter, bredd, kontur, mustasch), kropp/pose, bälte/knappar/pälskant/vantar/ben, säck (+storlek), pipa, övrig rekvisita, och utförande: skicklighet, proportioner, detaljnivå, **färgläggningens täckning och noggrannhet** (`fill_coverage`, `fill_neatness`). Högsta vikt (3) på utsnitt, mössans storlek/riktning, näsform/storlek, skäggets längd, glasögon, säck, skicklighet och färgläggning.
- **Analysen:** först fritext-observationer, sedan fälten; bild skickas med `detail: high`; strängare instruktion; **3 oberoende pass per bild med fältvis median/typvärde** (`OPENAI_ANALYSIS_PASSES`), och `analysis_spread` (största parvisa distans mellan passen) sparas. Bilder över `AN_MAX_SPREAD` (0,15, okalibrerad) listas i `uncertain_analyses`.
- **Profilen** räknar kropps- och proportionsfält bara över teckningar med det vanligaste utsnittet. Tidigare gav blandningen en omöjlig beskrivning (helkropp med huvud = 77 % av figuren, "inga ben").
- **Prompten** beskriver nu utsnitt, vinkel, mössa (storlek i ord, riktning), ansikte, näsa, skägg (längd/bredd/kontur), kropp, rekvisita, "Drawn details / Not drawn", skicklighet, färgläggningens täckning och slarv, samt vit bakgrund.
- **Live, 15 bilder, 3 pass:**
  - `low` reasoning: 48 analysanrop (193 131 in / 29 901 ut tokens) + 1 bild, **125 s**. Genomsnittlig `analysis_spread` 0,040 (max 0,067), inga osäkra bilder. `medium`: spread 0,049 (max 0,090), 178 s, fler output-tokens → **ingen vinst, `low` behålls**.
  - Ranking stabil mellan tre körningar (två reasoning-nivåer, före/efter prompt-rättning): topp 3 `glad_helkropp`, `vinkar_helkropp`, `minimal_helkropp` i samma ordning i alla tre; sist `tittar_over_kant`, `portratt_glasogon`/`enkel_helkropp`. Helkroppsbilder ligger nära referensen (helkropp), ansikts-/porträttbilder längre bort, vilket är rimligt.
  - QC-avvikelse 0,074 → 0,045 efter att profilen gjorts konsekvent.
  - Skalning: 75 bilder ≈ 5× → ca 1 miljon input-tokens och ca 10 minuter för analysen (8 parallella). Kostnad i USD okänd (priser saknas).
- Begränsning: bara AI-genererade testbilder, inga riktiga fotografier av handritade teckningar. Ranking har inte validerats mot mänsklig bedömning av vem som "borde" vinna.

## Fortfarande ej verifierat
- Riktiga fotograferade deltagarteckningar, kostnad i USD, tröskelvärden (`AVG_MAX_PROFILE_DISTANCE`, `AN_MAX_SPREAD`) och vikter.
- Hur väl rankingen stämmer med mänsklig bedömning.
- Galleriet i showen med 75 bilder.

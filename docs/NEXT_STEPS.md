# Nästa steg: registrering, perspektivrättning, ljusnormalisering

Status: inget av detta finns i koden. Importen (`app.py: upload`) gör bara EXIF-rotation, nedskalning och JPEG-sparning. Specen (`PRODUKTSPEC.md` §4) beskriver målet.

## Varför det spelar roll för AI-analysen
Schemat har fält som mäter storlek och position (`figure_height/width`, `face_height_pos`, `hat_size` m.fl., ca 20 % av vikten). Ett snett foto med olika marginaler ger skillnader som beror på fotot, inte teckningen. Färgfälten påverkas av vitbalans och skuggor. Formfälten (näsa, skägg, mössa) är mer robusta.

## Rekommenderad ordning (minst först)
1. **Verifiera först utan det** (se `VERIFICATION.md`): kör 10–15 riktiga teckningar fotograferade rakt uppifrån. Mät repeterbarheten. Om analysen redan är instabil hjälper inte bättre förbehandling.
2. **Ljusnormalisering** (liten): dela gråbilden med en kraftigt blurrad kopia (bakgrundsuppskattning), vitbalansera mot pappret, beskär inte. Pillow + NumPy, ca 30 rader, ingen ny beroende (NumPy finns). Gör det valbart och behåll originalet.
3. **ArUco + homografi** (GJORT, se README; kvar: prova med riktig utskrift och mobilfoton) (medel): `cv2.aruco.ArucoDetector` (ingår i `opencv-python-headless` ≥ 4.7), fyra markörer i en utskrivbar A4-mall, `cv2.getPerspectiveTransform` till fast kanvas (t.ex. 1024×1280). Kräver en `/print`-sida med mallen och markörkoordinater i kod. Ett nytt beroende: OpenCV.
4. **Manuell fyrhörnskorrigering** (störst): UI för att dra hörn när markörer saknas. Bygg först när steg 3 visat hur ofta det behövs.

## Var det kopplas in utan ombyggnad
- Ny modul `backend/imaging/registration.py` med `normalize(pil_image) -> (pil_image, status)`, anropad i `upload` mellan `exif_transpose` och `im.save`. `status` (`ok`/`needs_review`) sparas bredvid bilden. Allt nedströms (analys, pipeline, UI) är oförändrat.
- Analyscachen nyckelas på bildens bytes, så normaliserade bilder ger nya nycklar automatiskt. Lägg ändå in en `PREPROCESS_VERSION` i `result.json` → `method`.
- Tester: generera syntetiska A4-bilder med markörer, rotera/perspektivförvrängning, kontrollera att homografin återställer rityta inom några pixlar.

## Risker
- ArUco kräver att deltagarna ritar på mallen; vanligt papper fungerar bara med manuell fallback.
- Perspektivrättning kan inte rätta ritat motiv som är olika placerat inom rityta (det är en del av teckningen, inte ett fel).
- Ljuskorrigering kan tunna ut svaga blyertsstreck; kontrollera på riktiga foton.

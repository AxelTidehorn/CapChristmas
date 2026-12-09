"""All OpenAI-kontakt. Enda modulen som känner till SDK:t; nyckeln läses av SDK:t ur OPENAI_API_KEY (backend only)."""
import base64, io, json, os, threading
from dataclasses import dataclass, field

from PIL import Image

import features


@dataclass
class Settings:
    vision_model: str = field(default_factory=lambda: os.getenv("OPENAI_VISION_MODEL", "gpt-6.2-sol"))
    image_model: str = field(default_factory=lambda: os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2.6-sunburst"))
    image_size: str = field(default_factory=lambda: os.getenv("OPENAI_IMAGE_SIZE", "1024x1024"))
    image_quality: str = field(default_factory=lambda: os.getenv("OPENAI_IMAGE_QUALITY", "medium"))
    # GPT-6.2 tar ingen temperature. Tom sträng utelämnar reasoning-parametern helt.
    reasoning_effort: str = field(default_factory=lambda: os.getenv("OPENAI_REASONING_EFFORT", "low"))
    # Antal oberoende analyser per bild; fältvis median/typvärde används. Fler pass = stabilare men dyrare.
    analysis_passes: int = field(default_factory=lambda: int(os.getenv("OPENAI_ANALYSIS_PASSES", "3")))

    def meta(self) -> dict:
        return dict(self.__dict__)


INSTRUCTIONS = (
    "Du är en mycket noggrann visuell analytiker. Du får en bild av en jultomte (handritad teckning eller genererad bild) och ska fylla i ett fast schema. "
    "Arbeta metodiskt: skriv först observationerna, gå sedan igenom bilden område för område (utsnitt, mössa, ansikte, ögon, näsa, skägg, kropp, rekvisita, utförande) "
    "och fyll i varje fält utifrån det som faktiskt syns. Gissa inte vad som borde finnas; om något saknas eller är beskuret, välj 'none'/0/false. "
    "Använd mätpunkterna i fältbeskrivningarna och bedöm storlekar relativt det som anges (t.ex. mössans höjd relativt huvudet, skäggets längd relativt kroppen). "
    "Räkna med bildens egna proportioner, inte med vad som är typiskt för en tomte. Riktningar anges sett från betraktaren (vänster/höger i bilden). "
    "Var särskilt noga med: utsnitt (helkropp/halvkropp/ansikte), mössans storlek och riktning, näsans form och storlek, skäggets längd och bredd, om säck/glasögon/pipa finns, "
    "samt hur noggrant färgläggningen är gjord (täckning och om färgen håller sig inom linjerna). Alla som ritat har haft exakt samma ritmaterial: bedöm därför inte "
    "vilket material som använts, utan hur skickligt och hur noggrant tomten är ritad och hur uppgiften tolkats. Numeriska fält är heltal 0–100."
)


def _data_url(path: str, side: int = 1024) -> str:
    im = Image.open(path).convert("RGB")
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


class OpenAIService:
    def __init__(self, client=None, settings: Settings | None = None):
        if client is None:
            from openai import OpenAI
            client = OpenAI()
        self.client, self.settings = client, settings or Settings()
        self.usage = {"vision_calls": 0, "vision_input_tokens": 0, "vision_output_tokens": 0, "image_calls": 0,
                      "image_input_tokens": 0, "image_output_tokens": 0}
        self._lock = threading.Lock()

    def _track(self, kind: str, r):
        u = getattr(r, "usage", None)
        with self._lock:
            self.usage[kind + "_calls"] += 1
            for d in ("input", "output"):
                self.usage[f"{kind}_{d}_tokens"] += getattr(u, d + "_tokens", 0) or 0

    def analyze(self, path: str) -> dict:
        """Konsensus av `analysis_passes` oberoende analyser. Samma metod för deltagare och Genomsnittstomte."""
        return features.consensus([self._analyze_once(path) for _ in range(max(1, self.settings.analysis_passes))])

    def _analyze_once(self, path: str, retries: int = 1) -> dict:
        """En analys med Responses API + strict JSON-schema."""
        s = self.settings
        kw = {"reasoning": {"effort": s.reasoning_effort}} if s.reasoning_effort else {}
        for attempt in range(retries + 1):
            r = self.client.responses.create(
                model=s.vision_model, instructions=INSTRUCTIONS, **kw,
                input=[{"role": "user", "content": [
                    {"type": "input_text", "text": "Analysera tomten i bilden."},
                    {"type": "input_image", "image_url": _data_url(path), "detail": "high"},
                ]}],
                text={"format": {"type": "json_schema", "name": "santa_features", "strict": True, "schema": features.schema()}},
            )
            self._track("vision", r)
            try:
                return features.validate(json.loads(r.output_text))
            except (ValueError, json.JSONDecodeError):
                if attempt == retries:
                    raise

    def generate(self, prompt: str) -> bytes:
        s = self.settings
        r = self.client.images.generate(model=s.image_model, prompt=prompt, size=s.image_size, quality=s.image_quality, n=1)
        self._track("image", r)
        return base64.b64decode(r.data[0].b64_json)

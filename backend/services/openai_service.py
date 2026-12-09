"""All OpenAI-kontakt. Enda modulen som känner till SDK:t; nyckeln läses av SDK:t ur OPENAI_API_KEY (backend only)."""
import base64, io, json, os
from dataclasses import dataclass, field

from PIL import Image

import features


@dataclass
class Settings:
    vision_model: str = field(default_factory=lambda: os.getenv("OPENAI_VISION_MODEL", "gpt-4.1"))
    image_model: str = field(default_factory=lambda: os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-1"))
    image_size: str = field(default_factory=lambda: os.getenv("OPENAI_IMAGE_SIZE", "1024x1024"))
    image_quality: str = field(default_factory=lambda: os.getenv("OPENAI_IMAGE_QUALITY", "medium"))
    # Vissa modeller (t.ex. resonerande) avvisar temperature; sätt OPENAI_TEMPERATURE="" för att utelämna.
    temperature: str = field(default_factory=lambda: os.getenv("OPENAI_TEMPERATURE", "0"))

    def meta(self) -> dict:
        return {"vision_model": self.vision_model, "image_model": self.image_model, "image_size": self.image_size,
                "image_quality": self.image_quality, "temperature": self.temperature}


INSTRUCTIONS = (
    "Du är en noggrann visuell analytiker. Du får en bild av en jultomte (en handritad teckning eller en genererad bild). "
    "Fyll i varje fält i schemat utifrån vad som faktiskt syns. Gissa inte vad som borde finnas; om något saknas, välj 'none' "
    "eller 0. Numeriska fält är heltal 0–10 enligt fältbeskrivningen. Bedöm bara utseende, inte konstnärlig kvalitet."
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

    def analyze(self, path: str, retries: int = 1) -> dict:
        """Analysera en bild med Responses API + strict JSON-schema. Samma anrop för deltagare och Genomsnittstomte."""
        s = self.settings
        kw = {"temperature": float(s.temperature)} if s.temperature != "" else {}
        for attempt in range(retries + 1):
            r = self.client.responses.create(
                model=s.vision_model, instructions=INSTRUCTIONS, **kw,
                input=[{"role": "user", "content": [
                    {"type": "input_text", "text": "Analysera tomten i bilden."},
                    {"type": "input_image", "image_url": _data_url(path)},
                ]}],
                text={"format": {"type": "json_schema", "name": "santa_features", "strict": True, "schema": features.schema()}},
            )
            try:
                return features.validate(json.loads(r.output_text))
            except (ValueError, json.JSONDecodeError):
                if attempt == retries:
                    raise

    def generate(self, prompt: str) -> bytes:
        s = self.settings
        r = self.client.images.generate(model=s.image_model, prompt=prompt, size=s.image_size, quality=s.image_quality, n=1)
        return base64.b64decode(r.data[0].b64_json)

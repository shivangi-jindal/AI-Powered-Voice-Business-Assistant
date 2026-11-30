"""Sarvam Bulbul text-to-speech integration with a safe browser fallback."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"


def synthesize(text: str, language_code: str = "hi-IN") -> dict:
    """Return Sarvam base64 audio, or a signal for browser speech synthesis.

    Current Sarvam REST docs use ``language_code`` and support Bulbul v3/v4.
    Bulbul v2 and the legacy ``meera`` speaker are no longer listed, so this
    integration uses the supported Bulbul v3 Hindi voice ``ishita``.
    """
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key or not text.strip() or len(text) > 2500:
        return {"fallback": True, "text": text}

    payload = {
        "text": text,
        "language_code": language_code,
        "speaker": "ishita",
        "model": "bulbul:v3",
        "output_audio_codec": "wav",
    }
    request = Request(
        SARVAM_TTS_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "api-subscription-key": api_key,
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
        audios = result.get("audios") or []
        if not audios or not isinstance(audios[0], str):
            return {"fallback": True, "text": text}
        return {
            "fallback": False,
            "text": text,
            "audio_base64": audios[0],
            "audio_mime_type": "audio/wav",
        }
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return {"fallback": True, "text": text}

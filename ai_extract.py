"""Optional AI extraction layer for Kaam Parchi.

Uses any OpenAI-compatible chat completions endpoint. Configured through
OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_MODEL (see .env.example).
Without a key the app silently falls back to the local rule engine.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

ENV_FILE = Path(__file__).resolve().parent / ".env"
DEFAULT_BASE = "https://freebuff.com/api/v1/paid"
DEFAULT_MODEL = "deepseek-v4-flash"
# Google's OpenAI-compatible endpoint: the same code works with a Gemini key.
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_MODEL = "gemini-3-flash-preview"
# Google overloads the biggest flash models; fall down this list when one is busy.
GEMINI_FALLBACKS = (
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-flash-latest",
)
_MODEL_CACHE: str | None = None


class AIError(RuntimeError):
    """Raised when the AI layer cannot be used; callers fall back to local."""


def load_env(path: Path | None = None) -> None:
    """Tiny .env loader so the project needs no extra dependency."""
    env_path = path or ENV_FILE
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and not os.environ.get(key):
            os.environ[key] = value


def api_key() -> str:
    """First usable key: OpenAI-style, then a Gemini / Google key."""
    for name in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def using_gemini() -> bool:
    if os.getenv("OPENAI_API_KEY", "").strip():
        return False
    return bool(os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_API_KEY", "").strip())


def ai_enabled() -> bool:
    return bool(api_key())


def base_url() -> str:
    configured = os.getenv("OPENAI_BASE_URL", "").strip()
    if using_gemini():
        return GEMINI_BASE
    if configured:
        return configured.rstrip("/")
    return DEFAULT_BASE


def model_name() -> str:
    """Configured model, else whatever the catalog last gave us, else a sane default."""
    configured = os.getenv("OPENAI_MODEL", "").strip()
    if configured:
        return configured
    if using_gemini():
        return GEMINI_MODEL
    return _MODEL_CACHE or DEFAULT_MODEL


def _version_key(model_id: str) -> tuple[float, ...]:
    """"gemini-3.8-flash" sorts above "gemini-2.5-flash"."""
    return tuple(float(n) for n in re.findall(r"\d+(?:\.\d+)?", model_id)[:2])


def _pick_model(entry: dict[str, Any]) -> bool:
    model_id = str(entry.get("id") or "").lower()
    if not model_id:
        return False
    blocked = ("embed", "whisper", "tts", "image", "rerank", "moderation", "-vl")
    if any(word in model_id for word in blocked):
        return False
    capabilities = entry.get("capabilities")
    if isinstance(capabilities, dict) and capabilities.get("chat") is False:
        return False
    return True


def resolve_model(key: str) -> str:
    """Use OPENAI_MODEL when set, otherwise ask the account's catalog."""
    global _MODEL_CACHE
    configured = os.getenv("OPENAI_MODEL", "").strip()
    if configured:
        return configured
    if _MODEL_CACHE:
        return _MODEL_CACHE
    if using_gemini():
        return GEMINI_MODEL

    try:
        with httpx.Client(timeout=15) as client:
            response = client.get(
                f"{base_url()}/models", headers={"Authorization": f"Bearer {key}"}
            )
        if response.status_code < 400:
            entries = response.json().get("data") or []
            ids = [str(entry.get("id")) for entry in entries if isinstance(entry, dict) and _pick_model(entry)]
            # cheap, fast models first - this task is short structured extraction
            order = ("flash", "mini", "lite", "fast", "air", "turbo")

            def rank(model_id: str) -> int:
                low = model_id.lower()
                for index, word in enumerate(order):
                    if word in low:
                        return index
                return len(order)

            ids.sort(key=rank)
            if ids:
                _MODEL_CACHE = ids[0]
    except (httpx.HTTPError, ValueError):
        pass

    return _MODEL_CACHE or DEFAULT_MODEL


SYSTEM_PROMPT = """You are the billing brain of a small Indian shop (electrician, tailor, mechanic,
plumber, carpenter, salon). The user sends raw speech-to-text of what the shopkeeper said.
It can be Hindi, Hinglish, English, Tamil, Telugu, Bengali, Marathi, Gujarati, Kannada,
Malayalam, Punjabi or Urdu, and the transcription is often noisy or ungrammatical.

Return ONLY a JSON object (no markdown, no commentary) with exactly this shape:
{"items":[{"name":"Fan repair","quantity":1,"unit_price":500,"warranty_months":0}],
 "payment":{"status":"paid","amount_paid":null},
 "notes":"","customer":"","customer_phone":""}

Rules:
- "name": short plain English description of the work or goods ("Fan repair", "Wiring",
  "Cooler gas refill", "Shirt stitching"). Never output Devanagari/Tamil/etc. script.
  Keep a spoken brand with the goods: "paanch Bajaj fan" -> name "Bajaj Fan".
- "quantity": number of units; default 1 when not spoken. A number spoken BEFORE the
  goods is usually the quantity: "paanch Bajaj ke fan" is quantity 5, NOT a price.
- "unit_price": rupees per unit (never the line total). Split "5 metre pipe 250" into
  quantity 5 and unit_price 250. A rate spoken in a separate sentence ("500 par fan ki
  price hai") still belongs to the fan named just before - same item, not a new row.
- Only one row per real item. Never output a row whose name is a sentence fragment
  ("maine amol naam ke customer"), a customer name, or a payment mention.
- "warranty_months": integer; "ek saal"/"1 year" = 12, "dedh saal" = 18, "do mahine" = 2.
  A warranty spoken after all items applies to every item. 0 when not spoken.
- Amounts spoken in words: "paanch sau"=500, "dedh hazaar"=1500, "sava do hazaar"=2250,
  "dhai hazaar"=2500, "sau"=100, "hazaar"=1000, "lakh"=100000, "paune do hazaar"=1750.
- "payment": "paid" when the bill is settled, "udhaar" when nothing is paid yet,
  "partial" with amount_paid when part was paid. If the customer says "baaki kal denge",
  "udhaar", "credit", "baad me dega", that is udhaar. "aadha paisa de diya" is partial.
- Ignore billing filler and speech-recognition garbage: "total", "payment", "quantity",
  "price", "bill", "naam pe", "aa", "hmm". A spoken grand total is NOT an item.
- Money already received is payment, never an item: "2000 ka payment aa chuka hai" means
  amount_paid 2000 (status "partial" unless it covers the whole bill). "baaki delivery
  par" is a note about the balance, not an item.
- A customer name spoken with "naam" ("Amol naam ke customer") goes in "customer" and
  must NOT appear in any item name.
- "notes": one short English sentence for extra instructions (advance, servicing,
  fitting included), otherwise "".
- "customer": name if spoken, otherwise "". "customer_phone": 10-digit number if spoken.
- Never invent items, prices or quantities that were not spoken.

Example input: "fan theek kiya paanch sau, wiring ka kaam teen sau, do mahine warranty, baaki paisa kal dega"
Example output: {"items":[{"name":"Fan repair","quantity":1,"unit_price":500,"warranty_months":2},
{"name":"Wiring","quantity":1,"unit_price":300,"warranty_months":2}],
"payment":{"status":"udhaar","amount_paid":null},"notes":"","customer":"","customer_phone":""}

Example input: "maine amol naam ke customer ko paanch bajaj ke fan sell kiye, 500 par fan ki
price hai, chhah mahine ki warranty hai, 2000 ka payment aa chuka hai, bacha hua payment
delivery ke din aayega"
Example output: {"items":[{"name":"Bajaj Fan","quantity":5,"unit_price":500,"warranty_months":6}],
"payment":{"status":"partial","amount_paid":2000},
"notes":"Balance payment on delivery.","customer":"Amol","customer_phone":""}"""


def _json_from(content: str) -> dict[str, Any]:
    start = content.find("{")
    end = content.rfind("}")
    if start == -1 or end <= start:
        raise AIError("model did not return JSON")
    try:
        data = json.loads(content[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AIError(f"invalid JSON from model: {exc}") from exc
    if not isinstance(data, dict):
        raise AIError("model returned a non-object JSON value")
    return data


def _num(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.replace(",", "").replace("₹", "").replace("rs", "").strip()
        try:
            return float(cleaned)
        except ValueError:
            return default
    return default


_JUNK_NAME_WORDS = (
    "maine", "mainne", "naam", "customer", "bola", "kaha", "total", "payment",
    "paisa", "udhaar", "baaki", "quantity", "rupees", "rupaye",
)


def _junk_name(name: str) -> bool:
    low = name.lower()
    if len(low.replace(" ", "")) < 3:
        return True
    if not any(ch.isalpha() for ch in low):
        return True
    return any(word in low for word in _JUNK_NAME_WORDS)


def sanitize(data: dict[str, Any]) -> dict[str, Any]:
    """Force the model output into the same contract the local engine returns."""
    items: list[dict[str, Any]] = []
    for raw in data.get("items") or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        if not name or _junk_name(name):
            continue
        quantity = _num(raw.get("quantity"), 1.0)
        price = _num(raw.get("unit_price"), 0.0)
        warranty = int(_num(raw.get("warranty_months"), 0))
        if quantity <= 0 or quantity > 99999:
            quantity = 1.0
        if price < 1 or price > 10_000_000:
            continue
        warranty = max(0, min(120, warranty))
        items.append(
            {
                "name": name[:120],
                "quantity": round(quantity, 2),
                "unit_price": round(price, 2),
                "warranty_months": warranty,
            }
        )

    total = sum(item["quantity"] * item["unit_price"] for item in items)

    payment = data.get("payment") if isinstance(data.get("payment"), dict) else {}
    status = str(payment.get("status") or "paid").strip().lower()
    if status not in {"paid", "partial", "udhaar"}:
        status = "paid"
    amount = payment.get("amount_paid")
    amount_paid: float | None = None if amount is None else round(_num(amount), 2)
    if status == "partial":
        if amount_paid is None or amount_paid <= 0:
            status, amount_paid = "udhaar", None
        elif amount_paid >= total > 0:
            status, amount_paid = "paid", None
    elif status == "udhaar":
        amount_paid = None
    else:
        amount_paid = None

    phone = "".join(ch for ch in str(data.get("customer_phone") or "") if ch.isdigit())
    if len(phone) > 10:
        phone = phone[-10:]

    return {
        "items": items,
        "payment": {"status": status, "amount_paid": amount_paid},
        "notes": str(data.get("notes") or "").strip()[:600],
        "customer": str(data.get("customer") or "").strip()[:80],
        "customer_phone": phone if len(phone) == 10 else "",
    }


def ai_parse(text: str) -> dict[str, Any] | None:
    """Ask the configured model to understand the sentence. None when AI is off."""
    key = api_key()
    if not key:
        return None

    global _MODEL_CACHE
    payload = {
        "model": resolve_model(key),
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
    }

    def call(body: dict[str, Any]) -> httpx.Response | None:
        try:
            with httpx.Client(timeout=30) as client:
                return client.post(
                    f"{base_url()}/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                )
        except httpx.TimeoutException:
            return None
        except httpx.HTTPError as exc:
            raise AIError(f"network error ({exc.__class__.__name__})") from exc

    candidates = [payload["model"]]
    if using_gemini():
        candidates += [m for m in GEMINI_FALLBACKS if m not in candidates]

    response: httpx.Response | None = None
    for attempt, model in enumerate(candidates):
        payload["model"] = model
        response = call(payload)
        if response is None:
            if attempt >= 3:
                break
            continue
        if response.status_code == 400 and "response_format" in response.text:
            # some compatible endpoints reject json mode - retry as plain text
            payload.pop("response_format", None)
            response = call(payload)
            if response is None:
                continue
        busy = response.status_code in (429, 500, 502, 503, 504)
        retired = response.status_code == 404 and "no longer available" in response.text
        if (busy or retired) and attempt < 3:
            continue
        break

    if response is None:
        raise AIError("Gemini ne time out kiya - internet ya server busy")

    if response.status_code >= 400:
        detail = response.text[:220].replace("\n", " ")
        raise AIError(f"API {response.status_code}: {detail}")

    try:
        body = response.json()
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, ValueError) as exc:
        raise AIError("unexpected API response shape") from exc

    if using_gemini():
        _MODEL_CACHE = payload["model"]
    return sanitize(_json_from(content))

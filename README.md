# Kaam Parchi (काम पर्ची)

Voice-first billing for small Indian businesses. Speak the job in any Indian
language — Hindi, Hinglish, Marathi, Urdu, Tamil, Bengali, whatever comes out —
and get a clean **English** bill that is ready to print or send to the customer
on WhatsApp as a PDF.

Built for the **Scaler × Wispr Flow** hackathon.

## What it does

- **Speak the work.** Free-form speech ("रमेश को ढाई सौ का माल दिया, पचास उधार")
  is parsed into structured line items: customer name, items, quantity, rate,
  total, amount paid, balance due.
- **Pauses are fine.** Speech is accumulated with the Web Speech API; pausing
  does not erase or re-run what you already said.
- **Live bill preview** with five Indian bill formats: Cash Memo, Fee Receipt,
  Credit / Khata, GST Tax Invoice, Proforma / Estimate.
- **PDF, print, WhatsApp.** Server-rendered PDF (reportlab), an inline print
  path for offline vendors with their own printer, and a document upload to the
  WhatsApp Cloud API so the customer receives the PDF on their phone.
- **Works with no keys.** AI extraction uses any OpenAI-compatible endpoint
  (Gemini's OpenAI-compatible API works out of the box). Without a key the app
  starts anyway and falls back to a built-in rule-based English/Hinglish parser.

> New to Git or Docker? Read **[START_HERE.md](START_HERE.md)** — a step-by-step
> walkthrough of pushing to GitHub, running with Docker, deploying on Render,
> and adding the optional Gemini / WhatsApp keys.

## Run it with Docker (one command)

```bash
docker compose up --build
```

Then open <http://localhost:8000>. Compose publishes container port `8000` on
host port `8000`; the app listens on `0.0.0.0:8000`.

The app starts **without any keys**. To enable AI extraction and WhatsApp
sending, copy `.env.example` to `.env`, fill in what you have, and run compose
again (it passes those variables into the container):

```bash
cp .env.example .env
docker compose up --build
```

## Put it live with a public URL (optional)

The repo ships a Render blueprint (`render.yaml`) that builds this Dockerfile on
Render's free plan, so you get a real HTTPS link without installing Docker:

1. Push this repo to GitHub (public).
2. On <https://dashboard.render.com> choose **New → Blueprint**, pick the repo,
   and click **Apply**. Delete or skip the key prompts — they are optional.
3. Render gives you `https://kaam-parchi-xxxx.onrender.com`. HTTPS matters for
   the browser mic: the Web Speech API only runs on a secure origin.

Free instances sleep after 15 minutes idle, so the first hit can take ~30-60s
to wake. Because the filesystem is ephemeral, the bill counter restarts at 001
after a redeploy.

`.github/workflows/docker.yml` also builds the image on every push and publishes
it to `ghcr.io/<your-username>/kaam-parchi:latest`, so the app can be run
straight from the registry:

```bash
docker run -p 8000:8000 -e GEMINI_API_KEY=... ghcr.io/<your-username>/kaam-parchi:latest
```

## Run it without Docker

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Environment variables

All optional. Copy `.env.example` to `.env` (never commit `.env`).

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Any OpenAI-compatible key (Freebuff API, OpenAI, …) |
| `OPENAI_BASE_URL` | Base URL of that endpoint, e.g. `https://freebuff.com/api/v1/paid` |
| `OPENAI_MODEL` | Pin a model; blank = auto-select |
| `GEMINI_API_KEY` | Google Gemini key, used automatically when `OPENAI_API_KEY` is blank |
| `WHATSAPP_TOKEN` | Meta WhatsApp Cloud API system-user token |
| `WHATSAPP_PHONE_ID` | Meta "Phone number ID" (15–16 digits, not the phone number) |
| `WHATSAPP_WABA_ID` | Optional; used to look up the first number when phone id is blank |

Without an AI key the header shows *"AI extraction off · local engine"* and
bills are still produced by the local parser. Without WhatsApp credentials the
send button falls back to downloading the PDF.

## API

| Route | What it does |
|---|---|
| `GET /` | The app |
| `GET /api/status` | AI model, WhatsApp readiness, template list |
| `POST /api/parse` | Speech text → structured bill draft |
| `POST /api/pdf` | Bill → PDF (`?inline=1` for the browser print path) |
| `POST /api/whatsapp` | Upload the bill PDF and send it as a WhatsApp document |

## Layout

```
main.py          FastAPI app: bill model, totals, PDF templates, WhatsApp send
ai_extract.py    Optional LLM layer (OpenAI-compatible / Gemini), model fallback
voice_nlu.py     Local parser: Indic + Hinglish speech → English line items
static/index.html  Single-page UI (plain HTML/CSS/JS, no build step)
```

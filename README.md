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

)
```

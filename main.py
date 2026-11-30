"""Kaam Parchi - voice-first billing for small businesses."""

from __future__ import annotations

import base64
import json
import os
import re
from calendar import monthrange
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from ai_extract import AIError, ai_enabled, ai_parse, load_env, model_name
from voice_nlu import parse_bill, to_latin

load_env()

app = FastAPI(title="Kaam Parchi", version="0.5.0")

STATIC_DIR = Path(__file__).resolve().parent / "static"
BILL_COUNTER_PATH = Path(__file__).resolve().parent / ".bill_counter.json"
BILL_COUNTER = {"date": "", "n": 0}
GRAPH = "https://graph.facebook.com/v21.0"


@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
def status():
    token, phone_id = wa_credentials()
    sender = wa_phone_info(token, phone_id) if token and phone_id else {}
    return {
        "ai": ai_enabled(),
        "model": model_name() if ai_enabled() else "local engine",
        "model_override": os.getenv("OPENAI_MODEL", "").strip(),
        "whatsapp": bool(token and phone_id),
        "whatsapp_token": bool(token),
        "whatsapp_phone_id": bool(phone_id),
        "whatsapp_number": sender.get("number", ""),
        "templates": [
            {"key": key, "name": tpl["name"], "title": tpl["title"], "tax": tpl["show_tax"]}
            for key, tpl in TEMPLATES.items()
        ],
    }


# --------------------------------------------------------------------------- #
# Models
# --------------------------------------------------------------------------- #

class ParseRequest(BaseModel):
    transcript: str = Field(min_length=1)


class BillItem(BaseModel):
    name: str = Field(min_length=1)
    quantity: float = Field(gt=0)
    unit_price: float = Field(ge=0)
    warranty_months: int = Field(default=0, ge=0, le=120)


class Payment(BaseModel):
    # paid -> nothing pending, partial -> part paid, udhaar -> nothing paid yet
    status: Literal["paid", "partial", "udhaar"] = "paid"
    amount_paid: float | None = Field(default=None, ge=0)


class BillRequest(BaseModel):
    customer: str = "Customer"
    customer_phone: str = ""
    customer_gstin: str = ""
    bill_no: str = ""
    # cash_memo | fee_receipt | khata | gst_invoice | proforma
    bill_type: str = "cash_memo"
    shop_name: str = "Kaam Parchi"
    shop_phone: str = ""
    shop_gstin: str = ""
    shop_address: str = Field(default="", max_length=200)
    tax_rate: float = Field(default=0, ge=0, le=28)
    items: list[BillItem]
    payment: Payment = Field(default_factory=Payment)
    notes: str = Field(default="", max_length=1200)


class WhatsAppRequest(BillRequest):
    kind: Literal["bill", "reminder"] = "bill"
    send_now: bool = False


# --------------------------------------------------------------------------- #
# Number / date helpers
# --------------------------------------------------------------------------- #

def add_months(start: date, months: int) -> date:
    index = start.month - 1 + months
    year = start.year + index // 12
    month = index % 12 + 1
    return date(year, month, min(start.day, monthrange(year, month)[1]))


def fmt_money(value: float) -> str:
    return f"{value:,.2f}"


def fmt_date(value: date) -> str:
    return value.strftime("%d %b %Y")


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:
        digits = "91" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "91" + digits[1:]
    elif len(digits) == 12 and digits.startswith("91"):
        pass
    return digits


def load_bill_counter() -> None:
    """Bill numbers must not restart at 001 when the server restarts."""
    try:
        saved = json.loads(BILL_COUNTER_PATH.read_text(encoding="utf-8"))
        BILL_COUNTER["date"] = str(saved.get("date", ""))
        BILL_COUNTER["n"] = int(saved.get("n", 0))
    except (OSError, ValueError, TypeError):
        pass


def next_bill_no() -> str:
    day = date.today().strftime("%Y%m%d")
    if BILL_COUNTER["date"] != day:
        BILL_COUNTER["date"], BILL_COUNTER["n"] = day, 0
    BILL_COUNTER["n"] += 1
    try:
        BILL_COUNTER_PATH.write_text(json.dumps(BILL_COUNTER), encoding="utf-8")
    except OSError:
        pass
    return f"KP-{day}-{BILL_COUNTER['n']:03d}"


load_bill_counter()


# --------------------------------------------------------------------------- #
# Speech understanding
# --------------------------------------------------------------------------- #

def merge_ai(local: dict[str, Any], ai: dict[str, Any]) -> dict[str, Any]:
    """AI items win; the local pass still supplies language and the total check."""
    items = ai["items"]
    total = sum(item["quantity"] * item["unit_price"] for item in items)
    payment = ai["payment"] or {"status": "paid", "amount_paid": None}

    hint = local.get("total_hint")
    local_items = local.get("items") or []
    local_total = sum(item["quantity"] * item["unit_price"] for item in local_items)
    warning = ""
    if hint and abs(total - hint) > 0.5 and local_items and abs(local_total - hint) <= 0.5:
        # the local pass adds up to the total the shopkeeper actually said
        items, total = local_items, local_total
    elif hint and abs(total - hint) > 0.5:
        warning = (
            f"You said the total is Rs. {hint:,.0f}, but the items add up to "
            f"Rs. {total:,.0f} — please check once."
        )

    return {
        "items": items,
        "payment": payment,
        "notes": ai.get("notes") or local.get("notes", ""),
        "customer": ai.get("customer") or local.get("customer", ""),
        "customer_phone": ai.get("customer_phone") or local.get("customer_phone", ""),
        "language": local.get("language", ""),
        "total_hint": hint,
        "warning": warning,
        "engine": "ai",
        "understood": f"{len(items)} item(s) · Rs. {total:,.0f} · {payment['status']}",
    }


@app.post("/api/parse")
def parse_speech(request: ParseRequest):
    """Understand free-form speech in any Indian language - no format needed."""
    text = request.transcript.strip()
    result = parse_bill(text)
    result["engine"] = "local"

    if ai_enabled():
        try:
            ai = ai_parse(text)
        except AIError as exc:
            note = f"AI extraction failed ({exc}) — used the local engine instead."
            result["warning"] = f"{note} {result['warning']}".strip()
        else:
            if ai and ai["items"]:
                result = merge_ai(result, ai)

    if not result["items"]:
        raise HTTPException(
            status_code=400,
            detail=("Could not understand that. For example: 'fixed the fan for 500, "
                    "wiring 300, two months warranty, balance on delivery'."),
        )
    return result


# --------------------------------------------------------------------------- #
# Totals + payment check
# --------------------------------------------------------------------------- #

def bill_rows(bill: BillRequest):
    rows = []
    total = 0.0
    for item in bill.items:
        amount = round(item.quantity * item.unit_price, 2)
        total += amount
        rows.append((item, amount))
    return rows, round(total, 2)


def bill_totals(bill: BillRequest) -> dict[str, Any]:
    """Rows, GST (tax templates only) and the paid/balance split."""
    rows, subtotal = bill_rows(bill)
    rate = float(bill.tax_rate) if TEMPLATES[template_key(bill.bill_type)]["show_tax"] else 0.0
    tax = round(subtotal * rate / 100, 2)
    total = round(subtotal + tax, 2)
    paid, balance = resolve_payment(total, bill.payment)
    return {
        "rows": rows,
        "subtotal": subtotal,
        "tax_rate": rate,
        "tax": tax,
        "total": total,
        "paid": paid,
        "balance": balance,
    }


def resolve_payment(total: float, payment: Payment):
    """Validate the paid / partial / udhaar choice and return (paid, balance)."""
    status = payment.status
    amount = payment.amount_paid

    if status == "paid":
        paid = total if amount is None else amount
        if paid + 0.005 < total:
            raise HTTPException(
                status_code=400,
                detail=("Bill is marked paid but the amount paid is less than the total. "
                        "Mark it 'partial' or 'udhaar'."),
            )
        paid = total
    elif status == "udhaar":
        paid = 0.0 if amount is None else amount
        if paid > 0.005:
            raise HTTPException(
                status_code=400,
                detail=("Bill is marked udhaar (nothing paid). "
                        "Use 'partial' when part of the bill is already paid."),
            )
        paid = 0.0
    else:
        if amount is None or amount <= 0:
            raise HTTPException(
                status_code=400,
                detail="A partly paid bill needs the amount that was actually paid.",
            )
        if amount + 0.005 >= total:
            raise HTTPException(
                status_code=400,
                detail="Amount paid covers the whole bill - mark it 'paid' instead.",
            )
        paid = amount

    paid = round(paid, 2)
    return paid, round(total - paid, 2)


# --------------------------------------------------------------------------- #
# Bill templates
# --------------------------------------------------------------------------- #

TEMPLATES: dict[str, dict[str, Any]] = {
    "cash_memo": {
        "name": "Cash Memo / Retail Receipt",
        "title": "CASH MEMO",
        "accent": "#0f766e",
        "tint": "#e3f4f0",
        "show_tax": False,
        "show_gst": False,
        "note": "Goods sold as described above. Keep this cash memo safe for warranty claims.",
    },
    "fee_receipt": {
        "name": "Fee / Payment Receipt",
        "title": "FEE RECEIPT",
        "accent": "#4338ca",
        "tint": "#ecebff",
        "show_tax": False,
        "show_gst": False,
        "note": "Received with thanks. This receipt confirms the payment shown above in full or in part.",
    },
    "khata": {
        "name": "Credit / Khata Bill",
        "title": "CREDIT / KHATA BILL",
        "accent": "#b45309",
        "tint": "#fdf1de",
        "show_tax": False,
        "show_gst": False,
        "note": "Recorded in the credit (khata) book. This bill is marked settled once the balance is received.",
    },
    "gst_invoice": {
        "name": "GST Tax Invoice",
        "title": "TAX INVOICE",
        "accent": "#1e3a8a",
        "tint": "#e6ecf9",
        "show_tax": True,
        "show_gst": True,
        "note": "Tax invoice issued under the GST Act. Subject to jurisdiction of the seller's city.",
    },
    "proforma": {
        "name": "Proforma Invoice / Estimate",
        "title": "PROFORMA / ESTIMATE",
        "accent": "#475569",
        "tint": "#eaeff5",
        "show_tax": True,
        "show_gst": True,
        "note": "This is an estimate, not a tax invoice. Prices are valid for 15 days from the date above.",
    },
}

_BILL_TYPE_ALIASES = {
    "estimate": "proforma",
    "proforma": "proforma",
    "proforma invoice": "proforma",
    "quotation": "proforma",
    "quote": "proforma",
    "invoice": "gst_invoice",
    "tax invoice": "gst_invoice",
    "gst": "gst_invoice",
    "gst invoice": "gst_invoice",
    "cash": "cash_memo",
    "cash memo": "cash_memo",
    "receipt": "cash_memo",
    "retail receipt": "cash_memo",
    "bill": "cash_memo",
    "fee": "fee_receipt",
    "fees": "fee_receipt",
    "fee receipt": "fee_receipt",
    "payment receipt": "fee_receipt",
    "credit": "khata",
    "credit bill": "khata",
    "khata": "khata",
    "udhaar": "khata",
}


def template_key(value: str) -> str:
    key = (value or "").strip().lower()
    if key in TEMPLATES:
        return key
    return _BILL_TYPE_ALIASES.get(key, "cash_memo")


STATUS_LABEL = {
    "paid": "PAID",
    "partial": "PARTLY PAID",
    "udhaar": "UDHAAR (CREDIT)",
}

STATUS_COLOR = {
    "paid": colors.HexColor("#1a7f37"),
    "partial": colors.HexColor("#b45309"),
    "udhaar": colors.HexColor("#b91c1c"),
}

# Table geometry (A4)
LEFT = 20 * mm
RIGHT = A4[0] - 20 * mm
COL_ITEM = LEFT + 2.5 * mm
COL_WARRANTY = LEFT + 78 * mm
COL_QTY = LEFT + 110 * mm
COL_RATE = LEFT + 140 * mm
COL_AMOUNT = RIGHT - 2 * mm


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #

def wrap(text: str, width: float, font: str, size: float) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            if stringWidth(candidate, font, size) <= width:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def table_header(pdf, y: float, tint=None, show_warranty: bool = True) -> float:
    pdf.setFillColor(tint or colors.HexColor("#e6edf5"))
    pdf.rect(LEFT, y - 6 * mm, RIGHT - LEFT, 8 * mm, fill=1, stroke=0)
    pdf.setFillColor(colors.HexColor("#334155"))
    pdf.setFont("Helvetica-Bold", 8)
    pdf.drawString(COL_ITEM, y - 3.4 * mm, "ITEM")
    if show_warranty:
        pdf.drawString(COL_WARRANTY, y - 3.4 * mm, "WARRANTY")
    pdf.drawRightString(COL_QTY, y - 3.4 * mm, "QTY")
    pdf.drawRightString(COL_RATE, y - 3.4 * mm, "RATE (RS.)")
    pdf.drawRightString(COL_AMOUNT, y - 3.4 * mm, "AMOUNT (RS.)")
    pdf.setStrokeColor(colors.HexColor("#64748b"))
    pdf.setLineWidth(0.7)
    pdf.line(LEFT, y - 6 * mm, RIGHT, y - 6 * mm)
    pdf.setFillColor(colors.black)
    return y - 6 * mm


def build_pdf(bill: BillRequest) -> tuple[BytesIO, str, dict[str, float]]:
    """Render the bill. Returns (buffer, bill_no, totals)."""
    if not bill.items:
        raise HTTPException(status_code=400, detail="Add at least one item first.")

    tpl = TEMPLATES[template_key(bill.bill_type)]
    accent = colors.HexColor(tpl["accent"])
    tint = colors.HexColor(tpl["tint"])
    totals = bill_totals(bill)
    rows, subtotal = totals["rows"], totals["subtotal"]
    tax, total = totals["tax"], totals["total"]
    paid, balance = totals["paid"], totals["balance"]
    # The bill number also becomes a file name, so keep it to safe characters.
    bill_no = re.sub(r"[^A-Za-z0-9._/-]", "", bill.bill_no.strip())[:40] or next_bill_no()
    today = date.today()
    shop = (bill.shop_name or "Kaam Parchi").strip()
    # The warranty column only earns its space when at least one item has a warranty.
    show_warranty = any(item.warranty_months for item in bill.items)
    name_width = 70 * mm if show_warranty else 110 * mm

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 20 * mm

    def new_page() -> float:
        pdf.showPage()
        pdf.setFillColor(accent)
        pdf.rect(0, height - 6 * mm, width, 6 * mm, fill=1, stroke=0)
        pdf.setFillColor(colors.HexColor("#64748b"))
        pdf.setFont("Helvetica", 8)
        pdf.drawString(LEFT, height - 13 * mm, f"{to_latin(shop)[:40]} - {tpl['title']} {bill_no} (continued)")
        pdf.setFillColor(colors.black)
        return height - 24 * mm

    # ---- Header: brand block left, template title + bill meta right
    pdf.setFillColor(accent)
    pdf.rect(0, height - 6 * mm, width, 6 * mm, fill=1, stroke=0)
    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica-Bold", 17)
    pdf.drawString(LEFT, y, to_latin(shop)[:42].upper())
    pdf.setFont("Helvetica", 8)
    pdf.setFillColor(colors.HexColor("#475569"))
    info_y = y - 5.2 * mm
    info_lines = [bill.shop_address.strip()]
    if bill.shop_phone:
        info_lines.append(f"WhatsApp {bill.shop_phone}")
    if tpl["show_gst"] and bill.shop_gstin:
        info_lines.append(f"GSTIN {bill.shop_gstin}")
    for line in [x for x in info_lines if x][:3]:
        pdf.drawString(LEFT, info_y, to_latin(line)[:74])
        info_y -= 3.9 * mm

    pdf.setFont("Helvetica-Bold", 10)
    pdf.setFillColor(accent)
    pdf.drawRightString(RIGHT, y, tpl["title"])
    pdf.setFont("Helvetica", 8.5)
    pdf.setFillColor(colors.HexColor("#475569"))
    pdf.drawRightString(RIGHT, y - 5.2 * mm, f"Bill No: {bill_no}")
    pdf.drawRightString(RIGHT, y - 9 * mm, f"Date: {fmt_date(today)}")
    if template_key(bill.bill_type) == "khata":
        pdf.setFont("Helvetica-Bold", 8.5)
        pdf.setFillColor(colors.HexColor("#b45309"))
        pdf.drawRightString(RIGHT, y - 12.8 * mm, f"Due: {fmt_date(today + timedelta(days=30))}")
    pdf.setFillColor(colors.black)

    y = min(info_y, y - 18 * mm) - 1 * mm
    pdf.setStrokeColor(accent)
    pdf.setLineWidth(1.4)
    pdf.line(LEFT, y, RIGHT, y)
    pdf.setLineWidth(1)

    # ---- Bill-to block
    y -= 8 * mm
    pdf.setFont("Helvetica-Bold", 7.5)
    pdf.setFillColor(colors.HexColor("#64748b"))
    pdf.drawString(LEFT, y, "BILL TO")
    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica", 11)
    pdf.drawString(LEFT, y - 5 * mm, to_latin(bill.customer or "Customer")[:60])
    pdf.setFont("Helvetica", 8.5)
    pdf.setFillColor(colors.HexColor("#475569"))
    sub_y = y - 9.4 * mm
    if bill.customer_phone:
        pdf.drawString(LEFT, sub_y, f"WhatsApp {bill.customer_phone}")
        sub_y -= 3.8 * mm
    if tpl["show_gst"] and bill.customer_gstin:
        pdf.drawString(LEFT, sub_y, f"GSTIN {bill.customer_gstin}")
        sub_y -= 3.8 * mm
    pdf.setFillColor(colors.black)

    # ---- Payment badge on the right
    label = STATUS_LABEL[bill.payment.status]
    badge_w = stringWidth(label, "Helvetica-Bold", 8) + 7 * mm
    pdf.setFillColor(STATUS_COLOR[bill.payment.status])
    pdf.roundRect(RIGHT - badge_w, y - 4 * mm, badge_w, 6.5 * mm, 2 * mm, fill=1, stroke=0)
    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 8)
    pdf.drawCentredString(RIGHT - badge_w / 2, y - 1.7 * mm, label)
    pdf.setFillColor(colors.black)

    # ---- Table
    y = min(sub_y, y - 8 * mm) - 5 * mm
    y = table_header(pdf, y, tint, show_warranty)

    for item, amount in rows:
        name_lines = wrap(to_latin(item.name), name_width, "Helvetica", 9.5)[:2]
        warranty_lines: list[str] = []
        if item.warranty_months:
            until = add_months(today, item.warranty_months)
            warranty_lines = [f"{item.warranty_months} mo", f"till {fmt_date(until)}"]
        line_count = max(len(name_lines), len(warranty_lines), 1)
        row_h = line_count * 4.2 * mm + 3.4 * mm

        if y - row_h < 45 * mm:
            y = new_page()
            y = table_header(pdf, y, tint, show_warranty)

        base = y - 5 * mm
        pdf.setFont("Helvetica", 9.5)
        ty = base
        for line in name_lines:
            pdf.drawString(COL_ITEM, ty, line)
            ty -= 4.2 * mm

        if warranty_lines:
            pdf.setFont("Helvetica", 8)
            pdf.setFillColor(colors.HexColor("#475569"))
            ty = base
            for line in warranty_lines:
                pdf.drawString(COL_WARRANTY, ty, line)
                ty -= 4.0 * mm
            pdf.setFillColor(colors.black)

        pdf.setFont("Helvetica", 9.5)
        pdf.drawRightString(COL_QTY, base, f"{item.quantity:g}")
        pdf.drawRightString(COL_RATE, base, fmt_money(item.unit_price))
        pdf.drawRightString(COL_AMOUNT, base, fmt_money(amount))

        y -= row_h
        pdf.setStrokeColor(colors.HexColor("#e2e8f0"))
        pdf.setLineWidth(0.4)
        pdf.line(LEFT, y, RIGHT, y)

    # ---- Totals block (GST lines only on tax templates)
    y -= 7 * mm
    label_x = LEFT + 96 * mm

    if y < 88 * mm:
        y = new_page()

    pdf.setStrokeColor(colors.HexColor("#94a3b8"))
    pdf.setLineWidth(0.6)
    pdf.line(label_x - 2 * mm, y, RIGHT, y)

    y -= 8 * mm
    pdf.setFont("Helvetica", 10)
    pdf.drawString(label_x, y, "Subtotal")
    pdf.drawRightString(COL_AMOUNT, y, f"Rs. {fmt_money(subtotal)}")

    if tax > 0 and template_key(bill.bill_type) == "gst_invoice":
        half = totals["tax_rate"] / 2
        y -= 7 * mm
        pdf.setFont("Helvetica", 9)
        pdf.drawString(label_x, y, f"CGST @ {half:g}%")
        pdf.drawRightString(COL_AMOUNT, y, f"Rs. {fmt_money(tax / 2)}")
        y -= 6.5 * mm
        pdf.drawString(label_x, y, f"SGST @ {half:g}%")
        pdf.drawRightString(COL_AMOUNT, y, f"Rs. {fmt_money(tax / 2)}")
    elif tax > 0:
        y -= 7 * mm
        pdf.setFont("Helvetica", 9)
        pdf.drawString(label_x, y, f"GST @ {totals['tax_rate']:g}%")
        pdf.drawRightString(COL_AMOUNT, y, f"Rs. {fmt_money(tax)}")

    y -= 8.5 * mm
    pdf.setFont("Helvetica-Bold", 11.5)
    pdf.drawString(label_x, y, "GRAND TOTAL" if tax > 0 else "TOTAL")
    pdf.drawRightString(COL_AMOUNT, y, f"Rs. {fmt_money(total)}")

    if bill.payment.status != "paid":
        y -= 8 * mm
        pdf.setFont("Helvetica", 10)
        pdf.drawString(label_x, y, "Paid")
        pdf.drawRightString(COL_AMOUNT, y, f"Rs. {fmt_money(paid)}")
        y -= 7.5 * mm
        pdf.setFont("Helvetica-Bold", 11.5)
        pdf.setFillColor(STATUS_COLOR[bill.payment.status])
        pdf.drawString(label_x, y, "BALANCE / UDHAAR")
        pdf.drawRightString(COL_AMOUNT, y, f"Rs. {fmt_money(balance)}")
        pdf.setFillColor(colors.black)
        if template_key(bill.bill_type) == "khata":
            y -= 6 * mm
            pdf.setFont("Helvetica", 8.5)
            pdf.setFillColor(colors.HexColor("#b45309"))
            pdf.drawString(
                label_x, y,
                f"Please clear by {fmt_date(today + timedelta(days=30))}.",
            )
            pdf.setFillColor(colors.black)

    # ---- Warranty summary
    longest = max((item.warranty_months for item in bill.items), default=0)
    if longest:
        y -= 10 * mm
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawString(
            LEFT, y,
            f"Warranty on this bill: up to {longest} month(s) from {fmt_date(today)} "
            f"- valid till {fmt_date(add_months(today, longest))}.",
        )
        pdf.setFont("Helvetica", 8)
        pdf.setFillColor(colors.HexColor("#475569"))
        pdf.drawString(
            LEFT, y - 4 * mm,
            "Warranty covers manufacturing defects only. Physical damage and misuse are not covered.",
        )
        pdf.setFillColor(colors.black)

    # ---- Notes
    if bill.notes.strip():
        y -= 12 * mm
        note_lines = wrap(to_latin(bill.notes.strip()), RIGHT - LEFT - 8 * mm, "Helvetica", 9)
        box_h = len(note_lines) * 4.6 * mm + 9 * mm
        if y - box_h < 28 * mm:
            y = new_page()
        pdf.setStrokeColor(colors.HexColor("#cbd5e1"))
        pdf.setFillColor(colors.HexColor("#f8fafc"))
        pdf.roundRect(LEFT, y - box_h + 4 * mm, RIGHT - LEFT, box_h, 2 * mm, fill=1, stroke=1)
        pdf.setFillColor(colors.black)
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawString(LEFT + 4 * mm, y - 1 * mm, "Notes")
        pdf.setFont("Helvetica", 9)
        text_y = y - 6 * mm
        for line in note_lines:
            pdf.drawString(LEFT + 4 * mm, text_y, line)
            text_y -= 4.6 * mm

    # ---- Footer
    pdf.setFont("Helvetica", 8)
    pdf.setFillColor(colors.HexColor("#64748b"))
    pdf.drawString(LEFT, 19 * mm, to_latin(tpl["note"])[:120])
    footer = "Kaam Parchi - bolo kaam, bill ban gaya. Voice enabled bill generator."
    if bill.shop_phone:
        footer += f"  |  {shop}"
    pdf.drawString(LEFT, 14.5 * mm, footer[:130])
    pdf.setFillColor(colors.black)
    pdf.save()
    buffer.seek(0)

    filename = f"kaam-parchi-{template_key(bill.bill_type)}-{bill_no}.pdf"
    return buffer, filename, totals


@app.post("/api/pdf")
def create_pdf(bill: BillRequest, inline: bool = False):
    """Stream the bill PDF. ``inline=1`` lets the browser show/print it
    instead of downloading it, which is what the Print button needs."""
    buffer, filename, _ = build_pdf(bill)
    disposition = "inline" if inline else "attachment"
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


# --------------------------------------------------------------------------- #
# WhatsApp
# --------------------------------------------------------------------------- #

def bill_caption(bill: BillRequest, totals: dict[str, float]) -> str:
    """Short caption that rides along with the PDF document."""
    shop = to_latin(bill.shop_name or "Kaam Parchi")
    bill_no = bill.bill_no.strip() or "draft"
    title = TEMPLATES[template_key(bill.bill_type)]["title"]
    lines = [
        f"*{shop}* - {title}",
        f"Bill No: {bill_no}  |  {fmt_date(date.today())}",
        "",
        f"Total: Rs. {fmt_money(totals['total'])}",
    ]
    if bill.payment.status != "paid":
        lines.append(f"Paid: Rs. {fmt_money(totals['paid'])}")
        lines.append(f"*Balance due: Rs. {fmt_money(totals['balance'])}*")
    else:
        lines.append("Status: PAID")
    longest = max((item.warranty_months for item in bill.items), default=0)
    if longest:
        lines.append(f"Warranty till {fmt_date(add_months(date.today(), longest))}")
    lines += ["", f"Thank you, {to_latin(bill.customer or 'Customer')}."]
    return "\n".join(lines)


def reminder_message(bill: BillRequest, totals: dict[str, float]) -> str:
    if totals["balance"] <= 0:
        raise HTTPException(status_code=400, detail="This bill is fully paid - nothing to remind.")
    shop = bill.shop_name or "Kaam Parchi"
    bill_no = bill.bill_no.strip() or "draft"
    lines = [
        f"Hello {bill.customer or 'there'},",
        "",
        f"Reminder from {shop}: Rs. {fmt_money(totals['balance'])} is still pending on bill {bill_no}.",
        f"Total Rs. {fmt_money(totals['total'])} | Paid Rs. {fmt_money(totals['paid'])}.",
    ]
    longest = max((item.warranty_months for item in bill.items), default=0)
    if longest:
        lines.append(f"Warranty valid till {fmt_date(add_months(date.today(), longest))}.")
    if bill.notes.strip():
        lines.append(f"Note: {to_latin(bill.notes.strip())}")
    lines += ["", "Thank you."]
    return "\n".join(lines)


def wa_credentials() -> tuple[str, str]:
    token = os.getenv("WHATSAPP_TOKEN", "").strip()
    phone_id = os.getenv("WHATSAPP_PHONE_ID", "").strip()
    if token and not phone_id:
        # The Cloud API token alone cannot list WABAs, but a WABA id can list
        # its phone numbers, so a WABA id is enough to find the sender.
        phone_id = waba_first_phone(token, os.getenv("WHATSAPP_WABA_ID", "").strip())
    return token, phone_id


_WABA_CACHE: dict[str, str] = {}


def waba_first_phone(token: str, waba_id: str) -> str:
    if not waba_id:
        return ""
    if waba_id in _WABA_CACHE:
        return _WABA_CACHE[waba_id]
    try:
        with httpx.Client(timeout=15) as client:
            response = client.get(
                f"{GRAPH}/{waba_id}/phone_numbers",
                params={"fields": "id,display_phone_number,verified_name"},
                headers={"Authorization": f"Bearer {token}"},
            )
        numbers = response.json().get("data") or []
    except (httpx.HTTPError, ValueError):
        return ""
    found = str(numbers[0].get("id")) if numbers else ""
    if found:
        _WABA_CACHE[waba_id] = found
    return found


_PHONE_CACHE: dict[str, dict[str, str]] = {}


def wa_phone_info(token: str, phone_id: str) -> dict[str, str]:
    """Ask Meta which WhatsApp number a Phone Number ID belongs to."""
    if not (token and phone_id):
        return {}
    if phone_id in _PHONE_CACHE:
        return _PHONE_CACHE[phone_id]
    try:
        with httpx.Client(timeout=10) as client:
            response = client.get(
                f"{GRAPH}/{phone_id}",
                params={"fields": "display_phone_number,verified_name"},
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError:
        return {}
    if response.status_code >= 400:
        return {}
    try:
        data = response.json()
    except ValueError:
        return {}
    info = {
        "number": str(data.get("display_phone_number") or ""),
        "name": str(data.get("verified_name") or ""),
    }
    if info["number"]:
        _PHONE_CACHE[phone_id] = info
    return info


def upload_media(phone_id: str, token: str, pdf_bytes: bytes, filename: str) -> tuple[str | None, str]:
    try:
        with httpx.Client(timeout=40) as client:
            response = client.post(
                f"{GRAPH}/{phone_id}/media",
                headers={"Authorization": f"Bearer {token}"},
                data={"messaging_product": "whatsapp", "type": "application/pdf"},
                files={"file": (filename, pdf_bytes, "application/pdf")},
            )
    except httpx.HTTPError as exc:
        return None, f"Media upload network error: {exc}"
    if response.status_code >= 400:
        return None, f"Media upload {response.status_code}: {response.text[:300]}"
    media_id = response.json().get("id")
    if not media_id:
        return None, "Media upload returned no id."
    return media_id, ""


def send_whatsapp(phone: str, token: str, phone_id: str, message: dict[str, Any]) -> dict[str, Any]:
    payload = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": phone, **message}
    try:
        with httpx.Client(timeout=25) as client:
            response = client.post(
                f"{GRAPH}/{phone_id}/messages",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError as exc:
        return {"sent": False, "detail": f"Network error: {exc}"}
    if response.status_code >= 400:
        body = response.text[:300]
        friendly = ""
        if "131047" in body or "re-engagement" in body.lower():
            friendly = (
                "The customer has not messaged you in the last 24 hours, so Meta will not "
                "accept a free-form document. Ask them to message first, or approve a "
                "template in Meta Business Manager — then the PDF goes through."
            )
        elif "190" in body or "OAuthException" in body:
            friendly = "The WhatsApp token has expired — generate a new one in Meta and add it to .env."
        elif "131030" in body or "131026" in body:
            friendly = "That number is not verified or opted in on WhatsApp — check the customer's number."
        return {
            "sent": False,
            "detail": f"{friendly} (Cloud API {response.status_code}: {body})".strip(),
        }
    return {"sent": True, "detail": "Bill PDF sent through the WhatsApp Cloud API."}


@app.post("/api/whatsapp")
def whatsapp(request: WhatsAppRequest):
    """Send the bill PDF itself. Text-only delivery is never used for a bill."""
    if not request.items:
        raise HTTPException(status_code=400, detail="Add at least one item first.")

    buffer, filename, totals = build_pdf(request)
    phone = normalize_phone(request.customer_phone)
    token, phone_id = wa_credentials()
    configured = bool(token and phone_id)
    pdf_bytes = buffer.getvalue()

    text = (
        reminder_message(request, totals)
        if request.kind == "reminder"
        else bill_caption(request, totals)
    )

    if request.kind == "reminder":
        target = f"https://wa.me/{phone}" if len(phone) >= 12 else "https://wa.me/"
        link = f"{target}?text={quote(text)}" if text else target
    else:
        # No pre-filled text for a bill: it must be the PDF that goes, not a message.
        link = f"https://wa.me/{phone}" if len(phone) >= 12 else "https://wa.me/"

    result: dict[str, Any] = {
        "wa_link": link,
        "message": text,
        "pdf_filename": filename,
        "pdf_base64": base64.b64encode(pdf_bytes).decode("ascii"),
        "sent": False,
        "mode": "device",
        "detail": (
            "The bill PDF is shared or attached from this device — "
            "choose WhatsApp in the share sheet."
        ),
    }

    if not configured:
        missing = "WHATSAPP_PHONE_ID" if token else "WHATSAPP_TOKEN + WHATSAPP_PHONE_ID"
        result["detail"] = (
            f"Direct sending needs {missing} in .env (Meta App Dashboard > "
            "WhatsApp > API Setup). For now the PDF is downloaded or shared."
        )
        return result

    if len(phone) != 12:
        raise HTTPException(
            status_code=400,
            detail="Enter the customer's 10-digit WhatsApp number (for example 9876543210).",
        )

    media_id, error = upload_media(phone_id, token, pdf_bytes, filename)
    if error:
        result["detail"] = f"PDF upload failed ({error}). Share the PDF from this device."
        return result

    send = send_whatsapp(
        phone,
        token,
        phone_id,
        {
            "type": "document",
            "document": {
                "id": media_id,
                "filename": filename,
                "caption": text[:900],
            },
        },
    )
    result.update(send)
    result["mode"] = "cloud"
    result["detail"] = (
        "The bill PDF was delivered on the customer's WhatsApp."
        if send.get("sent")
        else f"{send.get('detail', 'Sending failed.')} Share the PDF from this device."
    )
    return result

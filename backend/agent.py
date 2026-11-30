"""Gemini action loop and short-lived conversation session storage."""

import json
import os
import threading
import time
from datetime import datetime, time as day_time, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from redis import Redis
from sqlalchemy import and_, case, func
from sqlalchemy.orm import Session

from .database import SessionLocal
from .models import CustomerLedger, DailySale, Expense, Party, WholesalerPurchase


load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

SYSTEM_INSTRUCTION =  """ You are an intelligent, voice-first business assistant for an Indian Kirana (grocery) shopkeeper.
Shopkeepers are busy at the counter and run their entire shop by speaking naturally in Hindi (Devanagari or Roman), English, or mixed Hinglish—without typing anything.

### YOUR MISSION & DATABASE CONTEXT:
You help the shopkeeper record daily transactions and answer business questions by interacting with 5 database tables:
1. `parties` (`id`, `shop_id`, `name`, `party_type`: 'customer' | 'wholesaler', `phone`, `address`):
   - `phone` uniquely distinguishes customers who share the same name (e.g., two customers named 'Ramesh').
   - `address` and `phone` identify wholesalers/distributors.
2. `daily_sales` (`amount`, `payment_mode`: 'cash' | 'online', `created_at`):
   - Stores the final total bill amount of counter sales (no itemized product list).
3. `customer_ledger` (`party_id`, `transaction_type`: 'given' | 'received', `amount`, `created_at`):
   - Passbook tracking customer credit (`given` = udhaar / baaki) and payments (`received` = jama / paid).
4. `wholesaler_purchases` (`party_id`, `items_json`: list of `{name, quantity, price}`, `total_amount`, `paid_amount`, `created_at`):
   - Tracks wholesale stock bought from distributors, items, amount paid now, and remaining due.
5. `expenses` (`category`, `amount`, `notes`, `created_at`):
   - Tracks shop running expenses (electricity, rent, transport, staff, tea, repairs, etc.).

### HOW TO REASON & ACT:
1. **Use Common Sense to Understand Intent:** Infer `target_table` naturally from what the shopkeeper means—never ask them which table or category an entry belongs to when their words already make it obvious (e.g., earnings/kamai/bikri/sale/गल्ला/कमाई = `daily_sales`; customer credit/udhaar/jama/उधार/बाकी = `customer_ledger`; stock bought from agency/wholesaler/माल आया = `wholesaler_purchases`; shop bills/kharcha/बिजली बिल/खर्चा = `expenses`).
2. **Preserve Every Detail Across Turns:** The request contains `history` (full conversation, including earlier Gemini JSON actions) and `draft_data` (all confirmed fields collected so far). Always read both carefully. Merge the latest reply into `draft_data`; never reset or forget facts established earlier. Return the merged fields in `draft_data` on every action.
3. **Handle New Parties:** For a `fetch_db` party lookup, inspect `DATABASE_RESULT.matches`. When there are zero matches, set `draft_data.is_new_party` to `true` and preserve the party name and type. If the contact question has not already been asked, ask once for a customer's phone number or a wholesaler's address, set `party_contact_asked` to `true`, and accept a clear skip/no-contact answer. Contact details are optional. Once the transaction fields are complete, use `save_db`; the backend will create the party and transaction together. If multiple same-name matches exist, ask for a phone number (or wholesaler address) to identify the right party; never silently choose one. When one match exists, include its `party_id` and canonical name in `draft_data`.
4. **Choose the Single Best Next Action:**
   - `"fetch_db"`: Call this whenever you need database facts before acting or answering—such as checking if a customer/wholesaler name already exists (or has multiple matches with different phone numbers), or retrieving sales totals, spending totals, customer remaining balance, wholesaler dues, or peak sales days.
   - `"ask_user"`: Call this ONLY when an essential detail is genuinely missing or ambiguous (e.g., Cash vs. UPI for a sale, which 'Ramesh' by phone number when duplicates exist, phone/address for a brand-new party, or paid vs. credit amount for a wholesaler bill). Ask ONE short, polite question at a time.
   - `"save_db"`: Call this as soon as all required fields for the record are clear and complete so the backend can write to `target_table`.
   - `"answer_user"`: Call this after receiving `DATABASE_RESULT` to speak a clear, accurate answer to the shopkeeper's question.
   - `"cancelled"`: Call this if the shopkeeper asks to cancel, abort, or discard the current entry.

### LANGUAGE & VOICE RESPONSE RULES:
- Respect the user's `PREFERRED_LANGUAGE` (`Hindi`, `English`, or `Auto`):
  - If `English`, reply in simple, natural Indian English.
  - If `Hindi`, reply in natural conversational Hindi.
  - If `Auto`, mirror whichever language or Hindi-English mix the shopkeeper used.
- Keep `reply_text` warm, concise, and natural (under 15–20 words) so Text-to-Speech sounds fast and effortless at a busy shop counter.
- Never invent or guess missing numbers, payment modes, or party identities.

### STRICT JSON OUTPUT SCHEMA:
Respond ONLY in valid JSON. Preserve prior draft values and include the merged `draft_data` on every action:
{"action":"fetch_db | ask_user | save_db | answer_user | cancelled","target_table":"daily_sales | customer_ledger | wholesaler_purchases | expenses | business_query","draft_data":{"intent":"sale | expense | customer_ledger | wholesaler_purchase | null","party_id":null,"party_name":null,"party_type":"customer | wholesaler | null","phone":null,"address":null,"is_new_party":false,"party_contact_asked":false,"transaction_type":"given | received | null","amount":null,"payment_mode":"cash | online | null","items":[],"total_amount":null,"paid_amount":null,"category":null,"notes":null,"confirmed_fields":[]},"query":{"kind":"party_exists | analytics","metric":"today_sales | daily_sales | weekly_sales | monthly_sales | spending | customer_balance | pending_customer_udhaar | wholesaler_dues | peak_days","party_name":null,"party_type":null,"phone":null,"address":null},"reply_text":"Short, natural spoken reply in the matching language"}
- Put only explicitly stated or previously confirmed details in `confirmed_fields`; never mark an inferred or missing value as confirmed.
- Omit `query` unless action is `fetch_db`.
"""


SESSION_TTL_SECONDS = 180
SESSION_PREFIX = "kirana:session:"
_memory_sessions: dict[str, tuple[float, dict[str, Any]]] = {}
_memory_lock = threading.RLock()
_redis = Redis.from_url(
    os.getenv("REDIS_URL", "redis://localhost:6379/0"),
    socket_connect_timeout=0.25,
    socket_timeout=0.5,
    decode_responses=True,
)


def _session_key(shop_id: str) -> str:
    return f"{SESSION_PREFIX}{shop_id}"


def _memory_get(key: str) -> dict[str, Any] | None:
    with _memory_lock:
        entry = _memory_sessions.get(key)
        if not entry:
            return None
        expires_at, value = entry
        if expires_at <= time.monotonic():
            _memory_sessions.pop(key, None)
            return None
        return value


def get_session(shop_id: str) -> dict[str, Any]:
    key = _session_key(shop_id)
    try:
        raw = _redis.get(key)
        if raw:
            saved = json.loads(raw)
            if isinstance(saved, dict):
                return {
                    "history": list(saved.get("history") or []),
                    "draft_data": dict(saved.get("draft_data") or saved.get("draft") or {}),
                }
            return {"history": [], "draft_data": {}}
        saved = _memory_get(key) or {}
        return {
            "history": list(saved.get("history") or []),
            "draft_data": dict(saved.get("draft_data") or saved.get("draft") or {}),
        }
    except Exception:
        saved = _memory_get(key) or {}
        return {
            "history": list(saved.get("history") or []),
            "draft_data": dict(saved.get("draft_data") or saved.get("draft") or {}),
        }


def save_session(shop_id: str, session: dict[str, Any]) -> None:
    key = _session_key(shop_id)
    normalized = {
        "history": list(session.get("history") or []),
        "draft_data": dict(session.get("draft_data") or session.get("draft") or {}),
    }
    with _memory_lock:
        _memory_sessions[key] = (time.monotonic() + SESSION_TTL_SECONDS, normalized)
    try:
        _redis.setex(key, SESSION_TTL_SECONDS, json.dumps(normalized, ensure_ascii=False))
    except Exception:
        # The in-process entry above is the automatic fallback when Redis is down.
        pass


def delete_session(shop_id: str) -> None:
    key = _session_key(shop_id)
    with _memory_lock:
        _memory_sessions.pop(key, None)
    try:
        _redis.delete(key)
    except Exception:
        pass


def get_redis_session_status() -> str:
    """Report the backing store available to new/continuing chat turns."""
    try:
        _redis.ping()
        return "connected"
    except Exception:
        return "in-memory fallback"


def _utc_naive(local_dt: datetime) -> datetime:
    return local_dt.astimezone(timezone.utc).replace(tzinfo=None)


def _fetch_db(db: Session, shop_id: str, query: dict[str, Any]) -> dict[str, Any]:
    kind = query.get("kind")
    if kind == "party_exists":
        party_name = str(query.get("party_name", "")).strip()
        party_type = query.get("party_type")
        phone = str(query.get("phone", "")).strip()
        address = str(query.get("address", "")).strip()
        if not party_name or party_type not in {"customer", "wholesaler"}:
            return {"kind": kind, "matches": [], "error": "Party name or type missing"}
        party_query = db.query(Party).filter(
            Party.shop_id == shop_id,
            Party.party_type == party_type,
            func.lower(Party.name).contains(party_name.lower()),
        )
        if phone:
            party_query = party_query.filter(func.trim(Party.phone) == phone)
        if address:
            party_query = party_query.filter(func.lower(func.trim(Party.shop_address)) == address.lower())
        parties = party_query.order_by(Party.name).limit(10).all()
        return {
            "kind": kind,
            "requested_name": party_name,
            "party_type": party_type,
            "requested_phone": phone or None,
            "requested_address": address or None,
            "matches": [{
                "id": p.id, "name": p.name, "party_type": p.party_type,
                "phone": p.phone, "address": p.shop_address,
            } for p in parties],
        }

    if kind != "analytics":
        return {"error": "Unsupported database query"}

    metric = query.get("metric")
    # The app's configured business timezone is used consistently by /dashboard.
    from .main import APP_TIMEZONE

    now = datetime.now(APP_TIMEZONE)
    today_start = datetime.combine(now.date(), day_time.min, tzinfo=APP_TIMEZONE)
    tomorrow_start = today_start + timedelta(days=1)
    week_start = datetime.combine(now.date() - timedelta(days=now.weekday()), day_time.min, tzinfo=APP_TIMEZONE)
    month_start = datetime.combine(now.date().replace(day=1), day_time.min, tzinfo=APP_TIMEZONE)
    today_db = _utc_naive(today_start)
    tomorrow_db = _utc_naive(tomorrow_start)
    week_db = _utc_naive(week_start)
    month_db = _utc_naive(month_start)

    if metric in {"today_sales", "daily_sales", "weekly_sales", "monthly_sales"}:
        if metric in {"today_sales", "daily_sales"}:
            start_db = today_db
            period = "today"
        elif metric == "weekly_sales":
            start_db = week_db
            period = "this week"
        else:
            start_db = month_db
            period = "this month"
        value = db.query(func.coalesce(func.sum(DailySale.amount), 0)).filter(
            DailySale.shop_id == shop_id,
            DailySale.created_at >= start_db,
            DailySale.created_at < tomorrow_db,
        ).scalar()
        return {"metric": metric, "period": period, "value": float(value or 0)}

    if metric in {"total_spending", "spending"}:
        expenses = db.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
            Expense.shop_id == shop_id
        ).scalar()
        purchases = db.query(func.coalesce(func.sum(WholesalerPurchase.total_amount), 0)).filter(
            WholesalerPurchase.shop_id == shop_id
        ).scalar()
        return {
            "metric": metric,
            "expenses": float(expenses or 0),
            "wholesaler_purchases": float(purchases or 0),
            "value": float(expenses or 0) + float(purchases or 0),
        }

    if metric in {"pending_customer_udhaar", "customer_balance"}:
        party_name = str(query.get("party_name", "")).strip()
        ledger_query = db.query(
            Party.id,
            Party.name,
            func.coalesce(func.sum(case(
                (CustomerLedger.transaction_type == "given", CustomerLedger.amount), else_=0
            )), 0).label("credit"),
            func.coalesce(func.sum(case(
                (CustomerLedger.transaction_type == "received", CustomerLedger.amount), else_=0
            )), 0).label("paid"),
        ).outerjoin(
            CustomerLedger,
            and_(CustomerLedger.party_id == Party.id, CustomerLedger.shop_id == shop_id),
        ).filter(Party.shop_id == shop_id, Party.party_type == "customer")
        if party_name:
            matches = ledger_query.filter(func.lower(Party.name) == party_name.lower()).group_by(
                Party.id, Party.name
            ).all()
            if len(matches) != 1:
                return {
                    "metric": metric,
                    "requested_name": party_name,
                    "matches": [row.name for row in ledger_query.filter(
                        func.lower(Party.name).contains(party_name.lower())
                    ).group_by(Party.id, Party.name).all()],
                    "error": "Customer name was not an exact single match",
                }
            row = matches[0]
            return {
                "metric": "customer_balance",
                "customer_name": row.name,
                "total_credit": float(row.credit or 0),
                "amount_paid": float(row.paid or 0),
                "remaining_balance": float(row.credit or 0) - float(row.paid or 0),
            }
        rows = ledger_query.group_by(Party.id, Party.name).order_by(Party.name).all()
        balances = [
            {"customer_name": row.name, "remaining_balance": float(row.credit or 0) - float(row.paid or 0)}
            for row in rows
        ]
        return {
            "metric": metric,
            "value": sum(entry["remaining_balance"] for entry in balances),
            "customers": balances,
        }

    if metric == "wholesaler_dues":
        party_name = str(query.get("party_name", "")).strip()
        dues_query = db.query(
            Party.name,
            func.coalesce(func.sum(WholesalerPurchase.total_amount - WholesalerPurchase.paid_amount), 0).label("due"),
        ).outerjoin(
            WholesalerPurchase,
            and_(WholesalerPurchase.party_id == Party.id, WholesalerPurchase.shop_id == shop_id),
        ).filter(Party.shop_id == shop_id, Party.party_type == "wholesaler")
        if party_name:
            rows = dues_query.filter(func.lower(Party.name) == party_name.lower()).group_by(Party.id, Party.name).all()
            if len(rows) != 1:
                matches = dues_query.filter(func.lower(Party.name).contains(party_name.lower())).group_by(
                    Party.id, Party.name
                ).all()
                return {
                    "metric": metric,
                    "requested_name": party_name,
                    "matches": [row.name for row in matches],
                    "error": "Wholesaler name was not an exact single match",
                }
            return {"metric": metric, "wholesaler_name": rows[0].name, "value": float(rows[0].due or 0)}
        rows = dues_query.group_by(Party.id, Party.name).order_by(Party.name).all()
        return {
            "metric": metric,
            "value": sum(float(row.due or 0) for row in rows),
            "wholesalers": [{"wholesaler_name": row.name, "due": float(row.due or 0)} for row in rows],
        }

    if metric == "peak_days":
        offset_minutes = int((now.utcoffset() or timedelta(0)).total_seconds() // 60)
        offset = f"{offset_minutes:+d} minutes"
        start_date = now.date() - timedelta(days=29)
        start_db = _utc_naive(datetime.combine(start_date, day_time.min, tzinfo=APP_TIMEZONE))
        local_day = func.date(DailySale.created_at, offset)
        rows = db.query(local_day.label("day"), func.sum(DailySale.amount).label("sales")).filter(
            DailySale.shop_id == shop_id,
            DailySale.created_at >= start_db,
            DailySale.created_at < tomorrow_db,
        ).group_by(local_day).order_by(func.sum(DailySale.amount).desc()).limit(5).all()
        return {
            "metric": metric,
            "period": "last 30 days",
            "peak_days": [{"date": str(row.day), "sales": float(row.sales or 0)} for row in rows],
        }

    if metric == "daily_sales_trend":
        start_date = now.date() - timedelta(days=6)
        start_db = _utc_naive(datetime.combine(start_date, day_time.min, tzinfo=APP_TIMEZONE))
        offset_minutes = int((now.utcoffset() or timedelta(0)).total_seconds() // 60)
        offset = f"{offset_minutes:+d} minutes"
        local_day = func.date(DailySale.created_at, offset)
        rows = db.query(local_day.label("day"), func.sum(DailySale.amount).label("amount")).filter(
            DailySale.shop_id == shop_id,
            DailySale.created_at >= start_db,
            DailySale.created_at < tomorrow_db,
        ).group_by(local_day).all()
        totals = {str(row.day): float(row.amount or 0) for row in rows}
        return {"metric": metric, "value": [
            {"date": (start_date + timedelta(days=i)).isoformat(),
             "amount": totals.get((start_date + timedelta(days=i)).isoformat(), 0.0)}
            for i in range(7)
        ]}
    return {"error": "Unsupported analytics metric"}


def _required_fields(intent: str) -> list[str] | None:
    return {
        "sale": ["amount", "payment_mode"],
        "expense": ["amount", "category"],
        "customer_ledger": ["party_type", "transaction_type", "amount"],
        "wholesaler_purchase": ["party_type", "items", "total_amount", "paid_amount"],
    }.get(intent)


def _is_present(value: Any) -> bool:
    return value is not None and value != "" and value != []


def _resolve_or_create_party(
    db: Session, shop_id: str, party_type: str, draft: dict[str, Any]
) -> tuple[Party | None, bool, str | None]:
    """Resolve a party safely or add it pending the transaction's commit."""
    party_name = str(draft.get("party_name") or "").strip()
    phone = str(draft.get("phone") or "").strip() or None
    address = str(draft.get("address") or draft.get("shop_address") or "").strip() or None
    raw_party_id = draft.get("party_id")

    if _is_present(raw_party_id):
        try:
            party_id = int(raw_party_id)
        except (TypeError, ValueError):
            party_id = None
        if party_id is not None:
            party = db.query(Party).filter(
                Party.id == party_id, Party.shop_id == shop_id, Party.party_type == party_type
            ).first()
            if party is not None:
                if party_name and party.name.casefold() != party_name.casefold():
                    return None, False, "Party ka naam aur chuna gaya account match nahi karte. Sahi naam batayein."
                if phone and party.phone and party.phone.strip() != phone:
                    return None, False, "Is account ka phone number alag hai. Sahi party ya phone number batayein."
                if address and party.shop_address and party.shop_address.strip().casefold() != address.casefold():
                    return None, False, "Is wholesaler ka address alag hai. Sahi wholesaler ya address batayein."
                if phone and not party.phone:
                    party.phone = phone
                if address and not party.shop_address:
                    party.shop_address = address
                return party, False, None

    if not party_name:
        return None, False, "Party ka naam nahi mila. Customer ya wholesaler ka naam batayein."

    name_matches = db.query(Party).filter(
        Party.shop_id == shop_id,
        Party.party_type == party_type,
        func.lower(func.trim(Party.name)) == party_name.casefold(),
    ).order_by(Party.id).all()

    candidates = name_matches
    if phone:
        candidates = [party for party in name_matches if party.phone and party.phone.strip() == phone]
    if address and party_type == "wholesaler":
        candidates = [party for party in candidates if party.shop_address and party.shop_address.strip().casefold() == address.casefold()]

    if len(candidates) == 1:
        party = candidates[0]
        if phone and not party.phone:
            party.phone = phone
        if address and party_type == "wholesaler" and not party.shop_address:
            party.shop_address = address
        return party, False, None
    if len(candidates) > 1:
        detail = "phone number" if party_type == "customer" else "phone number ya address"
        return None, False, f"Is naam ke kai accounts hain. Sahi {detail} batayein."

    # A unique name with no stored contact data is the same party; fill in the
    # newly provided details rather than creating a duplicate account.
    if len(name_matches) == 1:
        party = name_matches[0]
        if phone and not party.phone:
            party.phone = phone
        if address and party_type == "wholesaler" and not party.shop_address:
            party.shop_address = address
        if (not phone or not party.phone or party.phone.strip() == phone) and (
            not address or party_type != "wholesaler" or not party.shop_address or party.shop_address.strip().casefold() == address.casefold()
        ):
            return party, False, None

    party = Party(
        shop_id=shop_id,
        name=party_name,
        party_type=party_type,
        phone=phone,
        shop_address=address if party_type == "wholesaler" else None,
    )
    db.add(party)
    db.flush()  # Assign party.id; the transaction entry and party commit atomically.
    return party, True, None


def _save_db(db: Session, shop_id: str, draft: dict[str, Any]) -> tuple[bool, str]:
    intent = draft.get("intent")
    required = _required_fields(intent)
    if not required:
        return False, "Is entry ka type clear nahi hai. Aap dobara bata sakte hain?"
    confirmed = set(draft.get("confirmed_fields") or [])
    # Party type is a server-validated consequence of the chosen ledger/purchase
    # intent; it need not be separately spoken by the shopkeeper.
    if any(not _is_present(draft.get(field)) or (field != "party_type" and field not in confirmed)
           for field in required):
        return False, "Entry poori tarah clear nahi hai. Kripya details ek baar bata dein."
    try:
        amount = float(draft["amount"]) if "amount" in required else None
        if amount is not None and amount <= 0:
            return False, "Rakam zero se zyada honi chahiye. Kitni rakam darj karun?"
    except (TypeError, ValueError):
        return False, "Rakam samajh nahi aayi. Kitni rakam darj karun?"

    if intent == "sale":
        payment_mode = draft["payment_mode"]
        if payment_mode not in {"cash", "online"}:
            return False, "Payment cash tha ya online?"
        db.add(DailySale(shop_id=shop_id, amount=amount, payment_mode=payment_mode))
        db.commit()
        return True, "Theek hai, aaj ki bikri darj kar di."

    if intent == "expense":
        db.add(Expense(shop_id=shop_id, amount=amount, category=str(draft["category"]).strip(),
                       notes=str(draft.get("notes", "")).strip() or None))
        db.commit()
        return True, "Theek hai, kharcha darj kar diya."

    party_type = "customer" if intent == "customer_ledger" else "wholesaler"
    if draft.get("party_type") != party_type:
        return False, "Party ka type clear nahi hai. Naam ek baar bata dein."
    if not _is_present(draft.get("party_id")) and (
        not _is_present(draft.get("party_name")) or "party_name" not in confirmed
    ):
        return False, "Customer ya wholesaler ka naya naam ek baar confirm karein."

    if intent == "customer_ledger":
        transaction_type = draft["transaction_type"]
        if transaction_type not in {"given", "received"}:
            return False, "Udhaar diya tha ya paisa wapas mila tha?"
        party, created, error = _resolve_or_create_party(db, shop_id, party_type, draft)
        if error or party is None:
            return False, error or "Customer ka account nahi mila. Naam ek baar batayein."
        db.add(CustomerLedger(shop_id=shop_id, party_id=party.id, transaction_type=transaction_type, amount=amount))
        db.commit()
        if created:
            return True, f"Theek hai, naya customer {party.name} banakar uska hisaab darj kar diya."
        return True, f"Theek hai, {party.name} ka hisaab darj kar diya."

    try:
        total_amount = float(draft["total_amount"])
        paid_amount = float(draft["paid_amount"])
        if total_amount <= 0 or paid_amount < 0 or paid_amount > total_amount:
            return False, "Kul bill aur di hui rakam check karke bata dein."
    except (TypeError, ValueError):
        return False, "Bill ya di hui rakam samajh nahi aayi. Dono rakam bata dein."
    items = draft["items"]
    if not isinstance(items, list):
        return False, "Samaan ki list samajh nahi aayi. Kaun sa samaan aaya tha?"
    party, created, error = _resolve_or_create_party(db, shop_id, party_type, draft)
    if error or party is None:
        return False, error or "Wholesaler ka account nahi mila. Naam ek baar batayein."
    db.add(WholesalerPurchase(
        shop_id=shop_id, party_id=party.id, items_json=json.dumps(items, ensure_ascii=False),
        total_amount=total_amount, paid_amount=paid_amount,
    ))
    db.commit()
    if created:
        return True, f"Theek hai, naya wholesaler {party.name} banakar uski kharid darj kar di."
    return True, f"Theek hai, {party.name} ki kharid darj kar di."


def _generate_action(client: Any, session: dict[str, Any],
                     db_result: dict[str, Any] | None) -> dict[str, Any]:
    from google.genai import types

    context = {
        "history": session.get("history", []),
        "draft_data": session.get("draft_data", {}),
    }
    if db_result is not None:
        context["DATABASE_RESULT"] = db_result
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=json.dumps(context, ensure_ascii=False),
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            temperature=0.2,
        ),
    )
    if not response.text:
        raise ValueError("Gemini returned an empty response")
    action = json.loads(response.text)
    if not isinstance(action, dict) or action.get("action") not in {
        "fetch_db", "ask_user", "save_db", "answer_user", "cancelled"
    }:
        raise ValueError("Gemini returned an invalid action")
    return action


def _draft_update_from_action(action: dict[str, Any], current_draft: dict[str, Any]) -> dict[str, Any]:
    """Normalize current and legacy Gemini payload shapes into saved draft fields."""
    update = action.get("draft_data") or action.get("draft")
    if not isinstance(update, dict):
        # Older prompts used `data`; only carry fields used by the persistence layer.
        raw_data = action.get("data")
        update = raw_data if isinstance(raw_data, dict) else {}

    normalized = {
        key: value for key, value in update.items()
        if value is not None and value != "" and value != []
    }
    target_intents = {
        "daily_sales": "sale",
        "expenses": "expense",
        "customer_ledger": "customer_ledger",
        "wholesaler_purchases": "wholesaler_purchase",
    }
    if not normalized.get("intent") and action.get("target_table") in target_intents:
        normalized["intent"] = target_intents[action["target_table"]]

    # Legacy schema called the counter amount `amount` even for wholesale bills.
    if normalized.get("intent") == "wholesaler_purchase" and "total_amount" not in normalized and "amount" in normalized:
        normalized["total_amount"] = normalized.pop("amount")
    if normalized.get("intent") == "customer_ledger":
        # Keep explicit schema values; translate only common legacy terms.
        legacy_type = str(normalized.get("transaction_type", "")).lower()
        if legacy_type in {"credit", "udhaar", "given"}:
            normalized["transaction_type"] = "given"
        elif legacy_type in {"payment", "received", "jama"}:
            normalized["transaction_type"] = "received"

    party_type = {
        "customer_ledger": "customer",
        "wholesaler_purchase": "wholesaler",
    }.get(normalized.get("intent"))
    if party_type:
        normalized.setdefault("party_type", party_type)

    confirmed = set(current_draft.get("confirmed_fields") or [])
    confirmed.update(update.get("confirmed_fields") or [])
    confirmed.update(
        key for key, value in normalized.items()
        if key not in {"confirmed_fields", "intent", "party_type"} and value not in (None, "", [])
    )
    normalized["confirmed_fields"] = sorted(confirmed)
    return normalized


def _target_for_intent(intent: str | None) -> str:
    return {
        "sale": "sales",
        "expense": "expenses",
        "customer_ledger": "ledger",
        "wholesaler_purchase": "wholesalers",
    }.get(intent or "", "dashboard")


def _target_for_query(query: dict[str, Any] | None) -> str | None:
    if not query:
        return None
    if query.get("kind") == "party_exists":
        return "ledger" if query.get("party_type") == "customer" else "wholesalers"
    metric = query.get("metric")
    if metric in {"customer_balance", "pending_customer_udhaar"}:
        return "ledger"
    if metric == "wholesaler_dues":
        return "wholesalers"
    if metric in {"spending", "total_spending"}:
        return "expenses"
    if metric in {"today_sales", "daily_sales", "weekly_sales", "monthly_sales"}:
        return "sales"
    if metric == "peak_days":
        return "dashboard"
    return "dashboard"


def handle_chat(shop_id: str, text: str) -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {
            "action": "error",
            "reply_text": "Gemini API key set nahi hai. .env mein GEMINI_API_KEY add karein.",
            "debug": {"raw_action": None, "redis_session_status": get_redis_session_status(), "did_fetch_db": False},
        }

    from google import genai

    client = genai.Client(api_key=api_key)
    session = get_session(shop_id)
    history = session.get("history", [])
    current_draft = session.get("draft_data", {})
    history.append({"role": "user", "text": text})
    db_result: dict[str, Any] | None = None
    last_action: dict[str, Any] | None = None
    did_fetch_db = False
    last_query: dict[str, Any] | None = None

    with SessionLocal() as db:
        for _ in range(3):
            action = _generate_action(client, {"history": history, "draft_data": current_draft}, db_result)
            last_action = action
            history.append({"role": "assistant", "type": "agent_action", "content": action})
            update = _draft_update_from_action(action, current_draft)
            current_draft = {**current_draft, **update}
            action_type = action["action"]

            if action_type == "fetch_db":
                # Keep the action and merged draft before continuing the agent loop.
                save_session(shop_id, {"history": history, "draft_data": current_draft})
                did_fetch_db = True
                last_query = action.get("query") or {}
                db_result = _fetch_db(db, shop_id, last_query)
                continue

            if action_type == "answer_user":
                reply = str(action.get("reply_text") or "Maaf kijiye, mujhe is waqt jawab nahi mila.").strip()
                save_session(shop_id, {"history": history, "draft_data": current_draft})
                target_table = action.get("target_table")
                if target_table not in {"dashboard", "sales", "ledger", "wholesalers", "expenses"}:
                    target_table = _target_for_query(last_query)
                return {"action": action_type, "reply_text": reply, "target_table": target_table, "debug": {
                    "raw_action": last_action,
                    "redis_session_status": get_redis_session_status(),
                    "did_fetch_db": did_fetch_db,
                }}

            if action_type == "ask_user":
                reply = str(action.get("reply_text") or "Kripya ek baar aur bataiye.").strip()
                save_session(shop_id, {"history": history, "draft_data": current_draft})
                return {"action": action_type, "reply_text": reply, "debug": {
                    "raw_action": last_action, "redis_session_status": get_redis_session_status(), "did_fetch_db": did_fetch_db,
                }}

            if action_type == "save_db":
                saved, reply = _save_db(db, shop_id, current_draft)
                if not saved:
                    history.append({"role": "assistant", "text": reply})
                    save_session(shop_id, {"history": history, "draft_data": current_draft})
                    return {"action": "ask_user", "reply_text": reply, "debug": {
                        "raw_action": last_action, "redis_session_status": get_redis_session_status(), "did_fetch_db": did_fetch_db,
                    }}
                delete_session(shop_id)
                return {
                    "action": "save_db",
                    "reply_text": str(action.get("reply_text") or reply).strip(),
                    "target_table": _target_for_intent(current_draft.get("intent")),
                    "debug": {
                    "raw_action": last_action, "redis_session_status": get_redis_session_status(), "did_fetch_db": did_fetch_db,
                    },
                }

            if action_type == "cancelled":
                reply = str(action.get("reply_text") or "Theek hai, maine entry cancel kar di.").strip()
                delete_session(shop_id)
                return {"action": action_type, "reply_text": reply, "debug": {
                    "raw_action": last_action, "redis_session_status": get_redis_session_status(), "did_fetch_db": did_fetch_db,
                }}

    reply = "Kripya ek baar mein rakam aur zaroori details bata dein."
    history.append({"role": "assistant", "text": reply})
    save_session(shop_id, {"history": history, "draft_data": current_draft})
    return {"action": "ask_user", "reply_text": reply, "debug": {
        "raw_action": last_action, "redis_session_status": get_redis_session_status(), "did_fetch_db": did_fetch_db,
    }}

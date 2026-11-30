"""FastAPI application for the Kirana Voice App."""

import json
import os
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, inspect, text
from sqlalchemy.orm import Session

from .database import Base, SessionLocal, engine, get_db
from .models import CustomerLedger, DailySale, Expense, Party, WholesalerPurchase
from .agent import get_redis_session_status, handle_chat
from .tts import synthesize


BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.parent
STATIC_DIR = PROJECT_DIR / "static"
load_dotenv(PROJECT_DIR / ".env", override=False)
APP_TIMEZONE = ZoneInfo(os.getenv("APP_TIMEZONE", "Asia/Kolkata"))


def local_date_to_sqlite_utc(value: date) -> datetime:
    """Convert a shop-local date boundary to SQLite's UTC-naive timestamp."""
    return datetime.combine(value, time.min, tzinfo=APP_TIMEZONE).astimezone(timezone.utc).replace(tzinfo=None)


def date_period_bounds(period: str, today: date, offset: int = 0) -> tuple[date, date]:
    if period == "month":
        month_index = today.year * 12 + today.month - 1 + offset
        start = date(month_index // 12, month_index % 12 + 1, 1)
        next_start = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, next_start - timedelta(days=1)
    if period == "year":
        year = today.year + offset
        return date(year, 1, 1), date(year, 12, 31)
    start = today - timedelta(days=today.weekday()) + timedelta(days=7 * offset)
    return start, start + timedelta(days=6)


def seed_parties(db: Session) -> None:
    if db.query(Party.id).first() is not None:
        return
    db.add_all(
        [
            Party(shop_id="shop_1", name="Ramesh Sharma", party_type="customer"),
            Party(shop_id="shop_1", name="Ramesh Verma", party_type="customer"),
            Party(shop_id="shop_1", name="Gupta Traders", party_type="wholesaler"),
            Party(shop_id="shop_1", name="Gupta Cold Drinks", party_type="wholesaler"),
        ]
    )
    db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    # create_all does not add columns to an existing persistent SQLite volume.
    party_columns = {column["name"] for column in inspect(engine).get_columns("parties")}
    if "shop_address" not in party_columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE parties ADD COLUMN shop_address VARCHAR"))
    with SessionLocal() as db:
        seed_parties(db)
    yield


app = FastAPI(title="Kirana Voice App", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ChatRequest(BaseModel):
    shop_id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=4000)


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    language_code: str = Field(default="hi-IN", min_length=2, max_length=20)


@app.get("/", include_in_schema=False)
def home():
    page = STATIC_DIR / "index.html"
    if not page.is_file():
        raise HTTPException(status_code=500, detail="Main screen is missing")
    return FileResponse(page)


@app.get("/sales", include_in_schema=False)
@app.get("/dashboard", include_in_schema=False)
@app.get("/ledger", include_in_schema=False)
@app.get("/wholesalers", include_in_schema=False)
@app.get("/expenses", include_in_schema=False)
@app.get("/spending", include_in_schema=False)
@app.get("/history", include_in_schema=False)
def module_page():
    """Serve the shared shell; app.js renders the requested module route."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/status")
def status():
    """Expose non-secret runtime configuration for the screen status banner."""
    return {
        "gemini_api_key_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "sarvam_api_key_configured": bool(os.getenv("SARVAM_API_KEY", "").strip()),
        "redis_session_status": get_redis_session_status(),
    }


@app.post("/api/chat")
def chat(payload: ChatRequest):
    """Run the shop conversation; the agent atomically saves new parties with their first entry."""
    try:
        return handle_chat(payload.shop_id, payload.text.strip())
    except Exception as exc:
        # Do not expose API credentials or provider internals to callers.
        raise HTTPException(status_code=502, detail="Chat service is temporarily unavailable.") from exc


@app.post("/api/tts")
def text_to_speech(payload: TTSRequest):
    """Generate speech through Sarvam, falling back to browser speech on any failure."""
    return synthesize(payload.text, payload.language_code)


@app.get("/api/records/{shop_id}/sales")
def sales_records(
    shop_id: str,
    payment_mode: str | None = Query(default=None, pattern="^(cash|online)$"),
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(DailySale).filter(DailySale.shop_id == shop_id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must be on or before date_to")
    start_day = date_from or (datetime.now(APP_TIMEZONE).date() - timedelta(days=6))
    end_day = date_to or datetime.now(APP_TIMEZONE).date()
    start = local_date_to_sqlite_utc(start_day)
    end_exclusive = local_date_to_sqlite_utc(end_day + timedelta(days=1))
    query = query.filter(DailySale.created_at >= start, DailySale.created_at < end_exclusive)
    if payment_mode:
        query = query.filter(DailySale.payment_mode == payment_mode)
    total = query.count()
    rows = query.order_by(DailySale.created_at.desc(), DailySale.id.desc()).offset(offset).limit(limit).all()

    now = datetime.now(APP_TIMEZONE)
    offset_minutes = int((now.utcoffset() or timedelta(0)).total_seconds() // 60)
    local_day = func.date(DailySale.created_at, f"{offset_minutes:+d} minutes")
    daily_rows = db.query(local_day.label("day"), func.sum(DailySale.amount).label("total")).filter(
        DailySale.shop_id == shop_id, DailySale.created_at >= start, DailySale.created_at < end_exclusive
    )
    if payment_mode:
        daily_rows = daily_rows.filter(DailySale.payment_mode == payment_mode)
    daily_rows = daily_rows.group_by(local_day).order_by(local_day.desc()).all()
    daily_totals = [{"date": str(row.day), "amount": float(row.total or 0)} for row in daily_rows]
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "rows": [{
            "id": row.id,
            "amount": float(row.amount),
            "payment_mode": row.payment_mode,
            "created_at": row.created_at,
        } for row in rows],
        "daily_totals": daily_totals,
    }


@app.get("/api/records/{shop_id}/ledger")
def ledger_records(
    shop_id: str,
    pending_only: bool = False,
    balance_filter: str = Query(default="all", pattern="^(all|pending|cleared)$"),
    db: Session = Depends(get_db),
):
    rows = db.query(
        Party.id,
        Party.name,
        Party.phone,
        func.coalesce(func.sum(case(
            (CustomerLedger.transaction_type == "given", CustomerLedger.amount), else_=0
        )), 0).label("credit"),
        func.coalesce(func.sum(case(
            (CustomerLedger.transaction_type == "received", CustomerLedger.amount), else_=0
        )), 0).label("paid"),
    ).outerjoin(
        CustomerLedger,
        and_(CustomerLedger.party_id == Party.id, CustomerLedger.shop_id == shop_id),
    ).filter(Party.shop_id == shop_id, Party.party_type == "customer").group_by(
        Party.id, Party.name, Party.phone
    ).order_by(Party.name).all()
    result_rows = [{
        "party_id": row.id,
        "customer_name": row.name,
        "phone": row.phone,
        "total_credit": float(row.credit or 0),
        "amount_paid": float(row.paid or 0),
        "remaining_balance": float(row.credit or 0) - float(row.paid or 0),
    } for row in rows]
    if pending_only:
        balance_filter = "pending"
    if balance_filter == "pending":
        result_rows = [row for row in result_rows if row["remaining_balance"] > 0]
    elif balance_filter == "cleared":
        result_rows = [row for row in result_rows if row["remaining_balance"] <= 0]
    return {"rows": result_rows, "pending_only": balance_filter == "pending", "balance_filter": balance_filter}


@app.get("/api/records/{shop_id}/ledger/{party_id}")
def customer_ledger_history(shop_id: str, party_id: int, db: Session = Depends(get_db)):
    party = db.query(Party).filter(
        Party.id == party_id, Party.shop_id == shop_id, Party.party_type == "customer"
    ).first()
    if party is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    rows = db.query(CustomerLedger).filter(
        CustomerLedger.shop_id == shop_id, CustomerLedger.party_id == party_id
    ).order_by(CustomerLedger.created_at.asc(), CustomerLedger.id.asc()).all()
    running_balance = 0.0
    history = []
    for row in rows:
        delta = float(row.amount) if row.transaction_type == "given" else -float(row.amount)
        running_balance += delta
        history.append({
            "id": row.id,
            "transaction_type": row.transaction_type,
            "amount": float(row.amount),
            "signed_amount": delta,
            "balance_after": running_balance,
            "created_at": row.created_at,
        })
    return {
        "party_id": party.id,
        "customer_name": party.name,
        "phone": party.phone,
        "rows": history,
    }


@app.get("/api/records/{shop_id}/wholesalers")
def wholesaler_records(shop_id: str, db: Session = Depends(get_db)):
    rows = db.query(
        Party.id,
        Party.name,
        Party.phone,
        Party.shop_address,
        func.coalesce(func.sum(WholesalerPurchase.total_amount), 0).label("billed"),
        func.coalesce(func.sum(WholesalerPurchase.paid_amount), 0).label("paid"),
    ).outerjoin(
        WholesalerPurchase,
        and_(WholesalerPurchase.party_id == Party.id, WholesalerPurchase.shop_id == shop_id),
    ).filter(Party.shop_id == shop_id, Party.party_type == "wholesaler").group_by(
        Party.id, Party.name, Party.phone, Party.shop_address
    ).order_by(Party.name).all()
    return {"rows": [{
        "party_id": row.id,
        "wholesaler_name": row.name,
        "phone": row.phone,
        "shop_address": row.shop_address,
        "total_billed": float(row.billed or 0),
        "total_paid": float(row.paid or 0),
        "pending_due": float(row.billed or 0) - float(row.paid or 0),
    } for row in rows]}


@app.get("/api/records/{shop_id}/wholesalers/{party_id}")
def wholesaler_detail(shop_id: str, party_id: int, db: Session = Depends(get_db)):
    party = db.query(Party).filter(
        Party.id == party_id, Party.shop_id == shop_id, Party.party_type == "wholesaler"
    ).first()
    if party is None:
        raise HTTPException(status_code=404, detail="Wholesaler not found")
    purchases = db.query(WholesalerPurchase).filter(
        WholesalerPurchase.shop_id == shop_id, WholesalerPurchase.party_id == party_id
    ).order_by(WholesalerPurchase.created_at.asc(), WholesalerPurchase.id.asc()).all()
    bills = []
    for purchase in purchases:
        try:
            items = json.loads(purchase.items_json or "[]")
        except (TypeError, json.JSONDecodeError):
            items = []
        bills.append({
            "id": purchase.id,
            "items": items,
            "total_bill": float(purchase.total_amount or 0),
            "paid_amount": float(purchase.paid_amount or 0),
            "pending_due": float((purchase.total_amount or 0) - (purchase.paid_amount or 0)),
            "created_at": purchase.created_at,
        })
    total_billed = sum(bill["total_bill"] for bill in bills)
    total_paid = sum(bill["paid_amount"] for bill in bills)
    return {
        "party_id": party.id,
        "wholesaler_name": party.name,
        "phone": party.phone,
        "shop_address": party.shop_address,
        "total_billed": total_billed,
        "total_paid": total_paid,
        "pending_due": total_billed - total_paid,
        "purchases": bills,
    }


@app.get("/api/records/{shop_id}/purchases")
def wholesaler_purchase_records(
    shop_id: str,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(WholesalerPurchase, Party.name).join(
        Party, Party.id == WholesalerPurchase.party_id
    ).filter(WholesalerPurchase.shop_id == shop_id, Party.shop_id == shop_id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must be on or before date_to")
    if date_from:
        query = query.filter(WholesalerPurchase.created_at >= local_date_to_sqlite_utc(date_from))
    if date_to:
        query = query.filter(WholesalerPurchase.created_at < local_date_to_sqlite_utc(date_to + timedelta(days=1)))
    total = query.count()
    rows = query.order_by(WholesalerPurchase.created_at.desc(), WholesalerPurchase.id.desc()).offset(offset).limit(limit).all()
    records = []
    for purchase, name in rows:
        try:
            items = json.loads(purchase.items_json or "[]")
        except (TypeError, json.JSONDecodeError):
            items = []
        records.append({
            "id": purchase.id,
            "wholesaler_name": name,
            "items": items,
            "total_bill": float(purchase.total_amount or 0),
            "paid_amount": float(purchase.paid_amount or 0),
            "pending_due": float((purchase.total_amount or 0) - (purchase.paid_amount or 0)),
            "created_at": purchase.created_at,
        })
    return {"total": total, "limit": limit, "offset": offset, "rows": records}


@app.get("/api/records/{shop_id}/expenses")
def expense_records(
    shop_id: str,
    category: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Expense).filter(Expense.shop_id == shop_id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must be on or before date_to")
    if category:
        query = query.filter(Expense.category == category)
    if date_from:
        query = query.filter(Expense.created_at >= local_date_to_sqlite_utc(date_from))
    if date_to:
        query = query.filter(Expense.created_at < local_date_to_sqlite_utc(date_to + timedelta(days=1)))
    total = query.count()
    rows = query.order_by(Expense.created_at.desc(), Expense.id.desc()).offset(offset).limit(limit).all()
    categories = [row[0] for row in db.query(Expense.category).filter(
        Expense.shop_id == shop_id
    ).distinct().order_by(Expense.category).all()]
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "categories": categories,
        "rows": [{
            "id": row.id,
            "category": row.category,
            "amount": float(row.amount),
            "notes": row.notes,
            "created_at": row.created_at,
        } for row in rows],
    }


@app.get("/api/records/{shop_id}/spending")
def spending_records(
    shop_id: str,
    date_from: date,
    date_to: date,
    db: Session = Depends(get_db),
):
    """Return expense and wholesaler purchase rows inside a selected shop-local date range."""
    if date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must be on or before date_to")
    start = local_date_to_sqlite_utc(date_from)
    end = local_date_to_sqlite_utc(date_to + timedelta(days=1))
    expense_rows = db.query(Expense).filter(
        Expense.shop_id == shop_id, Expense.created_at >= start, Expense.created_at < end
    ).order_by(Expense.created_at.desc(), Expense.id.desc()).all()
    purchase_rows = db.query(WholesalerPurchase, Party.name).join(
        Party, Party.id == WholesalerPurchase.party_id
    ).filter(
        WholesalerPurchase.shop_id == shop_id, Party.shop_id == shop_id,
        WholesalerPurchase.created_at >= start, WholesalerPurchase.created_at < end,
    ).order_by(WholesalerPurchase.created_at.desc(), WholesalerPurchase.id.desc()).all()
    expenses = [{
        "id": row.id, "category": row.category, "amount": float(row.amount),
        "notes": row.notes, "created_at": row.created_at,
    } for row in expense_rows]
    purchases = []
    for purchase, name in purchase_rows:
        try:
            items = json.loads(purchase.items_json or "[]")
        except (TypeError, json.JSONDecodeError):
            items = []
        purchases.append({
            "id": purchase.id, "wholesaler_name": name, "items": items,
            "total_bill": float(purchase.total_amount), "paid_amount": float(purchase.paid_amount),
            "pending_due": float(purchase.total_amount - purchase.paid_amount), "created_at": purchase.created_at,
        })
    expense_total = sum(row["amount"] for row in expenses)
    purchase_total = sum(row["total_bill"] for row in purchases)
    return {
        "date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
        "expense_total": expense_total, "purchase_total": purchase_total,
        "total_spending": expense_total + purchase_total,
        "expenses": expenses, "purchases": purchases,
    }


@app.get("/dashboard/{shop_id}")
def dashboard(
    shop_id: str,
    selected_date: date | None = None,
    sales_period: str = Query(default="week", pattern="^(week|month|year)$"),
    spending_period: str = Query(default="week", pattern="^(week|month|year)$"),
    sales_period_offset: int = Query(default=0, ge=-120, le=120),
    spending_period_offset: int = Query(default=0, ge=-120, le=120),
    db: Session = Depends(get_db),
):
    """Return selected period totals plus a 60-day daily sales series."""
    now = datetime.now(APP_TIMEZONE)
    today = now.date()
    selected_day = selected_date or today
    sales_start_date, sales_end_date = date_period_bounds(sales_period, today, sales_period_offset)
    spending_start_date, spending_end_date = date_period_bounds(spending_period, today, spending_period_offset)
    today_start = datetime.combine(today, time.min, tzinfo=APP_TIMEZONE)
    tomorrow_start = today_start + timedelta(days=1)
    week_start_date = today - timedelta(days=today.weekday())
    week_start = datetime.combine(week_start_date, time.min, tzinfo=APP_TIMEZONE)

    # SQLite's CURRENT_TIMESTAMP is UTC and stores naive values. Normalize query
    # boundaries to UTC-naive so comparisons include the intended local calendar day.
    def sqlite_utc(value: datetime) -> datetime:
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    today_start_db = sqlite_utc(today_start)
    tomorrow_start_db = sqlite_utc(tomorrow_start)
    week_start_db = sqlite_utc(week_start)

    today_sales = db.query(func.coalesce(func.sum(DailySale.amount), 0)).filter(
        DailySale.shop_id == shop_id,
        DailySale.created_at >= today_start_db,
        DailySale.created_at < tomorrow_start_db,
    ).scalar()
    weekly_sales = db.query(func.coalesce(func.sum(DailySale.amount), 0)).filter(
        DailySale.shop_id == shop_id, DailySale.created_at >= week_start_db, DailySale.created_at < tomorrow_start_db
    ).scalar()

    # Spending tracks the full expense and purchase bills recorded, independent of payment status.
    expense_total = db.query(func.coalesce(func.sum(Expense.amount), 0)).filter(Expense.shop_id == shop_id).scalar()
    purchase_total = db.query(func.coalesce(func.sum(WholesalerPurchase.total_amount), 0)).filter(
        WholesalerPurchase.shop_id == shop_id
    ).scalar()
    total_spending = float(expense_total or 0) + float(purchase_total or 0)

    today_payment_rows = db.query(
        DailySale.payment_mode, func.coalesce(func.sum(DailySale.amount), 0)
    ).filter(
        DailySale.shop_id == shop_id,
        DailySale.created_at >= today_start_db,
        DailySale.created_at < tomorrow_start_db,
    ).group_by(DailySale.payment_mode).all()
    today_payment_split = {row[0]: float(row[1] or 0) for row in today_payment_rows}

    weekly_expenses = db.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
        Expense.shop_id == shop_id,
        Expense.created_at >= week_start_db,
        Expense.created_at < tomorrow_start_db,
    ).scalar()
    weekly_purchases = db.query(func.coalesce(func.sum(WholesalerPurchase.total_amount), 0)).filter(
        WholesalerPurchase.shop_id == shop_id,
        WholesalerPurchase.created_at >= week_start_db,
        WholesalerPurchase.created_at < tomorrow_start_db,
    ).scalar()

    selected_day_start = local_date_to_sqlite_utc(selected_day)
    selected_day_end = local_date_to_sqlite_utc(selected_day + timedelta(days=1))
    selected_day_sales = db.query(func.coalesce(func.sum(DailySale.amount), 0)).filter(
        DailySale.shop_id == shop_id, DailySale.created_at >= selected_day_start, DailySale.created_at < selected_day_end
    ).scalar()
    selected_day_split_rows = db.query(
        DailySale.payment_mode, func.coalesce(func.sum(DailySale.amount), 0)
    ).filter(
        DailySale.shop_id == shop_id, DailySale.created_at >= selected_day_start, DailySale.created_at < selected_day_end
    ).group_by(DailySale.payment_mode).all()
    selected_day_split = {row[0]: float(row[1] or 0) for row in selected_day_split_rows}

    sales_start_db = local_date_to_sqlite_utc(sales_start_date)
    sales_end_db = local_date_to_sqlite_utc(sales_end_date + timedelta(days=1))
    period_sales = db.query(func.coalesce(func.sum(DailySale.amount), 0)).filter(
        DailySale.shop_id == shop_id, DailySale.created_at >= sales_start_db, DailySale.created_at < sales_end_db
    ).scalar()
    spending_start_db = local_date_to_sqlite_utc(spending_start_date)
    spending_end_db = local_date_to_sqlite_utc(spending_end_date + timedelta(days=1))
    period_expenses = db.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
        Expense.shop_id == shop_id, Expense.created_at >= spending_start_db, Expense.created_at < spending_end_db
    ).scalar()
    period_purchases = db.query(func.coalesce(func.sum(WholesalerPurchase.total_amount), 0)).filter(
        WholesalerPurchase.shop_id == shop_id, WholesalerPurchase.created_at >= spending_start_db,
        WholesalerPurchase.created_at < spending_end_db,
    ).scalar()

    pending_customer_udhaar = db.query(
        func.coalesce(func.sum(case((CustomerLedger.transaction_type == "given", CustomerLedger.amount), else_=-CustomerLedger.amount)), 0)
    ).filter(CustomerLedger.shop_id == shop_id).scalar()
    wholesaler_dues = db.query(
        func.coalesce(func.sum(WholesalerPurchase.total_amount - WholesalerPurchase.paid_amount), 0)
    ).filter(WholesalerPurchase.shop_id == shop_id).scalar()

    start_day = today - timedelta(days=59)
    series_start = sqlite_utc(datetime.combine(start_day, time.min, tzinfo=APP_TIMEZONE))
    local_offset = now.utcoffset() or timedelta(0)
    offset_minutes = int(local_offset.total_seconds() // 60)
    offset_expression = f"{offset_minutes:+d} minutes"
    local_sales_day = func.date(DailySale.created_at, offset_expression)
    sales_by_date = db.query(
        local_sales_day.label("day"), DailySale.payment_mode,
        func.coalesce(func.sum(DailySale.amount), 0).label("amount")
    ).filter(
        DailySale.shop_id == shop_id, DailySale.created_at >= series_start, DailySale.created_at < tomorrow_start_db
    ).group_by(local_sales_day, DailySale.payment_mode).all()
    daily_totals: dict[str, dict[str, float]] = {}
    for row in sales_by_date:
        totals = daily_totals.setdefault(str(row.day), {"cash": 0.0, "online": 0.0})
        totals[row.payment_mode] = float(row.amount or 0)
    daily_sales = [
        {
            "date": (start_day + timedelta(days=offset)).isoformat(),
            "cash": daily_totals.get((start_day + timedelta(days=offset)).isoformat(), {}).get("cash", 0.0),
            "online": daily_totals.get((start_day + timedelta(days=offset)).isoformat(), {}).get("online", 0.0),
            "amount": sum(daily_totals.get((start_day + timedelta(days=offset)).isoformat(), {}).values()),
        }
        for offset in range(60)
    ]

    ledger_rows = db.query(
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
    ).filter(
        Party.shop_id == shop_id,
        Party.party_type == "customer",
    ).group_by(Party.id, Party.name).order_by(Party.name).all()
    customer_ledger = [
        {
            "party_id": row.id,
            "customer_name": row.name,
            "total_credit": float(row.credit or 0),
            "amount_paid": float(row.paid or 0),
            "remaining_balance": float(row.credit or 0) - float(row.paid or 0),
        }
        for row in ledger_rows
    ]

    purchase_rows = db.query(WholesalerPurchase, Party.name).join(
        Party, Party.id == WholesalerPurchase.party_id
    ).filter(
        WholesalerPurchase.shop_id == shop_id,
        Party.shop_id == shop_id,
    ).order_by(WholesalerPurchase.created_at.desc(), WholesalerPurchase.id.desc()).limit(10).all()
    recent_purchases = []
    for purchase, wholesaler_name in purchase_rows:
        try:
            items = json.loads(purchase.items_json or "[]")
        except (TypeError, json.JSONDecodeError):
            items = []
        recent_purchases.append({
            "id": purchase.id,
            "wholesaler_name": wholesaler_name,
            "items": items,
            "total_bill": float(purchase.total_amount or 0),
            "paid_amount": float(purchase.paid_amount or 0),
            "pending_due": float((purchase.total_amount or 0) - (purchase.paid_amount or 0)),
            "created_at": purchase.created_at,
        })

    expense_rows = db.query(Expense).filter(
        Expense.shop_id == shop_id
    ).order_by(Expense.created_at.desc(), Expense.id.desc()).limit(10).all()
    recent_expenses = [
        {
            "id": expense.id,
            "category": expense.category,
            "amount": float(expense.amount or 0),
            "notes": expense.notes,
            "created_at": expense.created_at,
        }
        for expense in expense_rows
    ]

    return {
        "shop_id": shop_id,
        "today_sales": float(today_sales or 0),
        "today_cash_sales": today_payment_split.get("cash", 0.0),
        "today_online_sales": today_payment_split.get("online", 0.0),
        "selected_date": selected_day.isoformat(),
        "selected_day_sales": float(selected_day_sales or 0),
        "selected_day_cash_sales": selected_day_split.get("cash", 0.0),
        "selected_day_online_sales": selected_day_split.get("online", 0.0),
        "sales_period": sales_period,
        "sales_period_offset": sales_period_offset,
        "sales_period_start": sales_start_date.isoformat(),
        "sales_period_end": sales_end_date.isoformat(),
        "selected_period_sales": float(period_sales or 0),
        "spending_period": spending_period,
        "spending_period_offset": spending_period_offset,
        "spending_period_start": spending_start_date.isoformat(),
        "spending_period_end": spending_end_date.isoformat(),
        "selected_period_expenses": float(period_expenses or 0),
        "selected_period_purchases": float(period_purchases or 0),
        "selected_period_spending": float(period_expenses or 0) + float(period_purchases or 0),
        "weekly_sales": float(weekly_sales or 0),
        "total_spending": float(total_spending or 0),
        "total_expenses": float(expense_total or 0),
        "total_wholesaler_purchases": float(purchase_total or 0),
        "weekly_expenses": float(weekly_expenses or 0),
        "weekly_wholesaler_purchases": float(weekly_purchases or 0),
        "pending_customer_udhaar": float(pending_customer_udhaar or 0),
        "wholesaler_dues": float(wholesaler_dues or 0),
        "daily_sales": daily_sales,
        "customer_ledger": customer_ledger,
        "recent_purchases": recent_purchases,
        "recent_expenses": recent_expenses,
    }


@app.get("/api/analytics/insights")
def business_insights(shop_id: str = Query(..., min_length=1), db: Session = Depends(get_db)):
    """Calculate sales insights using SQLite aggregates only; no LLM calls are made."""
    now = datetime.now(APP_TIMEZONE)
    today = now.date()
    offset_minutes = int((now.utcoffset() or timedelta(0)).total_seconds() // 60)
    local_offset = f"{offset_minutes:+d} minutes"

    # Average daily sales by weekday over the last twelve weeks.
    insight_start = local_date_to_sqlite_utc(today - timedelta(days=83))
    insight_end = local_date_to_sqlite_utc(today + timedelta(days=1))
    per_day = db.query(
        func.date(DailySale.created_at, local_offset).label("local_day"),
        func.sum(DailySale.amount).label("day_total"),
    ).filter(
        DailySale.shop_id == shop_id,
        DailySale.created_at >= insight_start,
        DailySale.created_at < insight_end,
    ).group_by(func.date(DailySale.created_at, local_offset)).subquery()
    weekday_rows = db.query(
        func.strftime("%w", per_day.c.local_day).label("weekday"),
        func.avg(per_day.c.day_total).label("average_sales"),
    ).group_by(func.strftime("%w", per_day.c.local_day)).all()
    weekday_averages = {int(row.weekday): float(row.average_sales or 0) for row in weekday_rows}
    weekday_names = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    peak_weekday = max(weekday_averages, key=weekday_averages.get) if weekday_averages else None
    weekday_baseline_values = [weekday_averages[index] for index in range(1, 6) if index in weekday_averages]
    weekday_baseline = sum(weekday_baseline_values) / len(weekday_baseline_values) if weekday_baseline_values else 0
    peak_average = weekday_averages.get(peak_weekday, 0) if peak_weekday is not None else 0
    peak_comparison = ((peak_average - weekday_baseline) / weekday_baseline * 100) if weekday_baseline else None

    this_week_start, this_week_end = date_period_bounds("week", today)
    previous_week_start, previous_week_end = date_period_bounds("week", today, -1)
    this_week_sales = db.query(func.coalesce(func.sum(DailySale.amount), 0)).filter(
        DailySale.shop_id == shop_id,
        DailySale.created_at >= local_date_to_sqlite_utc(this_week_start),
        DailySale.created_at < local_date_to_sqlite_utc(this_week_end + timedelta(days=1)),
    ).scalar()
    previous_week_sales = db.query(func.coalesce(func.sum(DailySale.amount), 0)).filter(
        DailySale.shop_id == shop_id,
        DailySale.created_at >= local_date_to_sqlite_utc(previous_week_start),
        DailySale.created_at < local_date_to_sqlite_utc(previous_week_end + timedelta(days=1)),
    ).scalar()
    current_value = float(this_week_sales or 0)
    previous_value = float(previous_week_sales or 0)
    growth = ((current_value - previous_value) / previous_value * 100) if previous_value else None

    payment_rows = db.query(
        DailySale.payment_mode, func.coalesce(func.sum(DailySale.amount), 0)
    ).filter(DailySale.shop_id == shop_id).group_by(DailySale.payment_mode).all()
    payment_totals = {row.payment_mode: float(row[1] or 0) for row in payment_rows}
    all_sales = sum(payment_totals.values())
    cash_total = payment_totals.get("cash", 0.0)
    upi_total = payment_totals.get("online", 0.0)

    pending_value = db.query(func.coalesce(func.sum(case(
        (CustomerLedger.transaction_type == "given", CustomerLedger.amount), else_=-CustomerLedger.amount
    )), 0)).filter(CustomerLedger.shop_id == shop_id).scalar()
    pending_total = max(0.0, float(pending_value or 0))
    total_sales = float(db.query(func.coalesce(func.sum(DailySale.amount), 0)).filter(
        DailySale.shop_id == shop_id
    ).scalar() or 0)
    pending_by_customer = db.query(
        Party.name,
        Party.phone,
        (func.coalesce(func.sum(case(
            (CustomerLedger.transaction_type == "given", CustomerLedger.amount), else_=-CustomerLedger.amount
        )), 0)).label("balance"),
    ).join(CustomerLedger, and_(CustomerLedger.party_id == Party.id, CustomerLedger.shop_id == shop_id)).filter(
        Party.shop_id == shop_id, Party.party_type == "customer"
    ).group_by(Party.id, Party.name, Party.phone).having(
        func.sum(case((CustomerLedger.transaction_type == "given", CustomerLedger.amount), else_=-CustomerLedger.amount)) > 0
    ).order_by(func.sum(case(
        (CustomerLedger.transaction_type == "given", CustomerLedger.amount), else_=-CustomerLedger.amount
    )).desc()).first()

    return {
        "shop_id": shop_id,
        "peak_business_day": {
            "weekday": weekday_names[peak_weekday] if peak_weekday is not None else None,
            "average_daily_sales": peak_average,
            "weekday_average_sales": weekday_baseline,
            "above_weekday_average_pct": peak_comparison,
            "sample_days": 84,
        },
        "week_over_week": {
            "current_week_sales": current_value,
            "previous_week_sales": previous_value,
            "percent_change": growth,
        },
        "payment_mode_trend": {
            "cash_total": cash_total,
            "upi_total": upi_total,
            "cash_pct": cash_total / all_sales * 100 if all_sales else 0,
            "upi_pct": upi_total / all_sales * 100 if all_sales else 0,
            "total_sales": all_sales,
        },
        "udhaar_health": {
            "pending_customer_udhaar": pending_total,
            "total_sales": total_sales,
            "udhaar_to_sales_pct": pending_total / total_sales * 100 if total_sales else None,
            "top_pending_customer": None if pending_by_customer is None else {
                "name": pending_by_customer.name,
                "phone": pending_by_customer.phone,
                "balance": float(pending_by_customer.balance or 0),
            },
        },
    }

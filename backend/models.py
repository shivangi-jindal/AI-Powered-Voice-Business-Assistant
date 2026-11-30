"""SQLAlchemy models for shop parties, sales, ledgers, purchases and expenses."""

from sqlalchemy import CheckConstraint, Column, DateTime, Float, ForeignKey, Integer, String, func

from .database import Base


class Party(Base):
    __tablename__ = "parties"
    __table_args__ = (CheckConstraint("party_type IN ('customer', 'wholesaler')", name="ck_parties_type"),)

    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String, nullable=False, index=True)
    name = Column(String, nullable=False)
    party_type = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    shop_address = Column(String, nullable=True)


class DailySale(Base):
    __tablename__ = "daily_sales"
    __table_args__ = (CheckConstraint("payment_mode IN ('cash', 'online')", name="ck_daily_sales_payment_mode"),)

    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String, nullable=False, index=True)
    amount = Column(Float, nullable=False)
    payment_mode = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)


class CustomerLedger(Base):
    __tablename__ = "customer_ledger"
    __table_args__ = (CheckConstraint("transaction_type IN ('given', 'received')", name="ck_customer_ledger_type"),)

    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String, nullable=False, index=True)
    party_id = Column(Integer, ForeignKey("parties.id"), nullable=False, index=True)
    transaction_type = Column(String, nullable=False)
    amount = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)


class WholesalerPurchase(Base):
    __tablename__ = "wholesaler_purchases"

    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String, nullable=False, index=True)
    party_id = Column(Integer, ForeignKey("parties.id"), nullable=False, index=True)
    items_json = Column(String, nullable=False, default="[]")
    total_amount = Column(Float, nullable=False)
    paid_amount = Column(Float, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)


class Expense(Base):
    __tablename__ = "expenses"

    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String, nullable=False, index=True)
    category = Column(String, nullable=False)
    amount = Column(Float, nullable=False)
    notes = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)

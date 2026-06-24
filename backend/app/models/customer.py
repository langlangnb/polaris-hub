from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Customer(Base, TimestampMixin):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint(
            "data_source_id",
            "external_user_id",
            name="uq_customers_data_source_external_user_id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    data_source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"), nullable=False)
    external_user_id: Mapped[int] = mapped_column(nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    username: Mapped[str | None] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    balance: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    total_recharged: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    concurrency_limit: Mapped[int] = mapped_column(nullable=False, default=0)
    current_concurrency: Mapped[int] = mapped_column(nullable=False, default=0)
    allowed_groups_json: Mapped[list | dict | None] = mapped_column(JSON)
    last_active_at: Mapped[datetime | None]
    last_used_at: Mapped[datetime | None]
    raw_payload_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class CustomerBalanceSnapshot(Base):
    __tablename__ = "customer_balance_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False)
    balance: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    total_recharged: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CustomerUsageSnapshot(Base):
    __tablename__ = "customer_usage_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False)
    today_actual_cost: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    total_actual_cost: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    by_platform_json: Mapped[list | dict | None] = mapped_column(JSON)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CustomerBalanceHistory(Base):
    __tablename__ = "customer_balance_history"
    __table_args__ = (
        UniqueConstraint(
            "customer_id",
            "external_record_id",
            name="uq_customer_balance_history_customer_external_record_id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False)
    external_record_id: Mapped[int] = mapped_column(nullable=False)
    code: Mapped[str | None] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    value: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    used_by: Mapped[int | None]
    used_at: Mapped[datetime | None]
    created_at_remote: Mapped[datetime | None]
    notes: Mapped[str | None] = mapped_column(Text)
    raw_payload_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CustomerTagAssignment(Base):
    __tablename__ = "customer_tag_assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False)
    tag_definition_id: Mapped[int] = mapped_column(ForeignKey("tag_definitions.id"), nullable=False)
    assign_source: Mapped[str] = mapped_column(String(20), nullable=False)
    evidence_json: Mapped[dict | None] = mapped_column(JSON)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    released_at: Mapped[datetime | None]

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, JSON, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class DataSource(Base, TimestampMixin):
    __tablename__ = "data_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    base_url: Mapped[str] = mapped_column(String(255), nullable=False)
    login_path_override: Mapped[str | None] = mapped_column(String(255))
    group_path_override: Mapped[str | None] = mapped_column(String(255))
    timezone: Mapped[str] = mapped_column(String(50), default="Asia/Shanghai")
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    health_status: Mapped[str] = mapped_column(String(20), default="healthy", nullable=False)
    last_login_at: Mapped[datetime | None]
    last_sync_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    cached_balance_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    cached_balance_unit: Mapped[str | None] = mapped_column(String(30))
    cached_balance_raw: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    cached_balance_updated_at: Mapped[datetime | None]

    credential: Mapped["SourceCredential | None"] = relationship(
        back_populates="data_source",
        cascade="all, delete-orphan",
        uselist=False,
    )

    @property
    def username(self) -> str | None:
        return self.credential.username if self.credential else None

    @property
    def extra_login_payload_json(self) -> dict | None:
        return self.credential.extra_login_payload_json if self.credential else None


class SourceCredential(Base, TimestampMixin):
    __tablename__ = "source_credentials"

    id: Mapped[int] = mapped_column(primary_key=True)
    data_source_id: Mapped[int] = mapped_column(
        ForeignKey("data_sources.id"),
        nullable=False,
        unique=True,
    )
    username: Mapped[str] = mapped_column(String(120), nullable=False)
    password_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    auth_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    auth_state_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    auth_expires_at: Mapped[datetime | None]
    extra_login_payload_json: Mapped[dict | None] = mapped_column(JSON)

    data_source: Mapped["DataSource"] = relationship(back_populates="credential")

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class GroupRateSnapshot(Base):
    __tablename__ = "group_rate_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    data_source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"), nullable=False)
    group_external_id: Mapped[str | None] = mapped_column(String(120))
    group_name: Mapped[str] = mapped_column(String(150), nullable=False)
    group_desc: Mapped[str | None] = mapped_column(Text)
    platform_name: Mapped[str | None] = mapped_column(String(50))
    rate_multiplier: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False)
    status: Mapped[str | None] = mapped_column(String(30))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_payload_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    data_source = relationship("DataSource")

    @property
    def data_source_name(self) -> str | None:
        return self.data_source.name if self.data_source else None

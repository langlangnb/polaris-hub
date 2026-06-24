from sqlalchemy import Boolean, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class TagDefinition(Base, TimestampMixin):
    __tablename__ = "tag_definitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    color: Mapped[str] = mapped_column(String(20), nullable=False, default="blue")
    tag_source: Mapped[str] = mapped_column(String(20), nullable=False, default="system")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TagRule(Base, TimestampMixin):
    __tablename__ = "tag_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    tag_definition_id: Mapped[int] = mapped_column(ForeignKey("tag_definitions.id"), nullable=False)
    priority: Mapped[int] = mapped_column(nullable=False, default=100)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    logic_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    description: Mapped[str | None] = mapped_column(Text)

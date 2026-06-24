from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import ORMModel


class TagDefinitionCreate(BaseModel):
    code: str
    name: str
    color: str = "blue"
    tag_source: str = "custom"
    is_enabled: bool = True


class TagDefinitionOut(ORMModel):
    id: int
    code: str
    name: str
    color: str
    tag_source: str
    is_enabled: bool
    created_at: datetime
    updated_at: datetime


class TagRuleCreate(BaseModel):
    tag_definition_id: int
    priority: int = 100
    is_enabled: bool = True
    logic_json: dict
    description: str | None = None


class TagRuleUpdate(BaseModel):
    priority: int | None = None
    is_enabled: bool | None = None
    logic_json: dict | None = None
    description: str | None = None


class TagRuleOut(ORMModel):
    id: int
    tag_definition_id: int
    priority: int
    is_enabled: bool
    logic_json: dict
    description: str | None
    created_at: datetime
    updated_at: datetime

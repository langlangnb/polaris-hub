from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AdminUser
from app.core.database import get_db
from app.models.tag_rule import TagDefinition, TagRule
from app.schemas.common import MessageResponse
from app.schemas.tag_rule import (
    TagDefinitionCreate,
    TagDefinitionOut,
    TagRuleCreate,
    TagRuleOut,
    TagRuleUpdate,
)


router = APIRouter(dependencies=[AdminUser])
tag_rule_router = APIRouter(dependencies=[AdminUser])


@router.get("", response_model=list[TagDefinitionOut])
def list_tags(db: Session = Depends(get_db)) -> list[TagDefinition]:
    return list(db.scalars(select(TagDefinition).order_by(TagDefinition.id.asc())))


@router.post("", response_model=TagDefinitionOut, status_code=status.HTTP_201_CREATED)
def create_tag(payload: TagDefinitionCreate, db: Session = Depends(get_db)) -> TagDefinition:
    tag = TagDefinition(**payload.model_dump())
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return tag


@tag_rule_router.get("", response_model=list[TagRuleOut])
def list_tag_rules(db: Session = Depends(get_db)) -> list[TagRule]:
    return list(db.scalars(select(TagRule).order_by(TagRule.priority.desc())))


@tag_rule_router.post("", response_model=TagRuleOut, status_code=status.HTTP_201_CREATED)
def create_tag_rule(payload: TagRuleCreate, db: Session = Depends(get_db)) -> TagRule:
    rule = TagRule(**payload.model_dump())
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@tag_rule_router.put("/{rule_id}", response_model=TagRuleOut)
def update_tag_rule(rule_id: int, payload: TagRuleUpdate, db: Session = Depends(get_db)) -> TagRule:
    rule = db.get(TagRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="规则不存在")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(rule, key, value)
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@tag_rule_router.delete("/{rule_id}", response_model=MessageResponse)
def delete_tag_rule(rule_id: int, db: Session = Depends(get_db)) -> MessageResponse:
    rule = db.get(TagRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="规则不存在")
    db.delete(rule)
    db.commit()
    return MessageResponse(message="规则已删除")

from datetime import datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.base import Base
from app.models.customer import Customer, CustomerTagAssignment, CustomerUsageSnapshot
from app.models.tag_rule import TagDefinition, TagRule
from app.services.rules.tag_engine import tag_rule_engine


def create_session_factory():
    engine = create_engine(
        "sqlite://",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    Base.metadata.create_all(engine)
    return SessionLocal


def test_tag_engine_handles_naive_usage_snapshot_datetimes() -> None:
    session_factory = create_session_factory()

    with session_factory() as db:
        tag = TagDefinition(
            id=1,
            code="high_cost",
            name="高消费",
            color="red",
            tag_source="system",
            is_enabled=True,
        )
        rule = TagRule(
            id=1,
            tag_definition_id=1,
            priority=100,
            is_enabled=True,
            logic_json={
                "logic": "and",
                "conditions": [
                    {"field": "avg_daily_cost_3d", "op": ">=", "value": 1},
                ],
            },
            description="命中高消费客户",
        )
        customer = Customer(
            id=1,
            data_source_id=1,
            external_user_id=1001,
            email="user@example.com",
            username="tester",
            role="user",
            status="active",
            balance=2,
            total_recharged=20,
            concurrency_limit=1,
            current_concurrency=0,
            allowed_groups_json=["gpt"],
            raw_payload_json={},
        )
        usage = CustomerUsageSnapshot(
            customer_id=1,
            today_actual_cost=3,
            total_actual_cost=10,
            by_platform_json={"gpt": 3},
            captured_at=datetime.utcnow(),
        )
        db.add_all([tag, rule, customer, usage])
        db.commit()

        created = tag_rule_engine.evaluate(db)
        assignment = db.scalar(
            select(CustomerTagAssignment).where(CustomerTagAssignment.customer_id == 1)
        )

    assert created == 1
    assert assignment is not None

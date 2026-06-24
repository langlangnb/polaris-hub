from sqlalchemy.orm import Session

from app.services.rules.alert_engine import alert_rule_engine
from app.services.rules.tag_engine import tag_rule_engine


async def evaluate_rules(db: Session) -> dict:
    tags = tag_rule_engine.evaluate(db)
    alerts = await alert_rule_engine.evaluate(db)
    return {"tags": tags, "alerts": alerts}

"""relax pool rate binding group unique

Revision ID: 0007_relax_pool_rate_binding_group_unique
Revises: 0006_add_pool_rate_bindings
Create Date: 2026-06-26 15:05:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0007_relax_pool_rate_binding_group_unique"
down_revision = "0006_add_pool_rate_bindings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("pool_rate_bindings") as batch_op:
        batch_op.drop_constraint("uq_pool_rate_bindings_upstream_group", type_="unique")
    op.create_index(
        "ix_pool_rate_bindings_upstream_source_group_key",
        "pool_rate_bindings",
        ["upstream_data_source_id", "upstream_group_key"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_pool_rate_bindings_upstream_source_group_key",
        table_name="pool_rate_bindings",
    )
    with op.batch_alter_table("pool_rate_bindings") as batch_op:
        batch_op.create_unique_constraint(
            "uq_pool_rate_bindings_upstream_group",
            ["upstream_data_source_id", "upstream_group_key"],
        )

"""Store seller XenPlatform account IDs."""

from alembic import op
import sqlalchemy as sa


revision = "f6a4c82d1b09"
down_revision = "f84c2a7d1e90"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "users" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("users")}
    if "xendit_seller_account_id" not in columns:
        op.add_column(
            "users",
            sa.Column("xendit_seller_account_id", sa.String(length=128), nullable=True),
        )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if "users" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("users")}
    if "xendit_seller_account_id" in columns:
        op.drop_column("users", "xendit_seller_account_id")

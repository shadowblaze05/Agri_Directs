"""Persist the marketplace payment route setting."""

from alembic import op
import sqlalchemy as sa


revision = "d1f6b3a8c204"
down_revision = "ca71d9e40b26"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "app_settings" not in inspector.get_table_names():
        op.create_table(
            "app_settings",
            sa.Column("setting_key", sa.Text(), primary_key=True),
            sa.Column("setting_value", sa.Text(), nullable=False),
        )

    op.execute(
        sa.text(
            "INSERT INTO app_settings(setting_key, setting_value) "
            "VALUES ('online_payments_enabled', '1') "
            "ON CONFLICT (setting_key) DO NOTHING"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO app_settings(setting_key, setting_value) "
            "VALUES ('xendit_commission_percent', '0') "
            "ON CONFLICT (setting_key) DO NOTHING"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO app_settings(setting_key, setting_value) "
            "VALUES ('marketplace_payment_route', 'seller_direct') "
            "ON CONFLICT (setting_key) DO NOTHING"
        )
    )


def downgrade():
    pass

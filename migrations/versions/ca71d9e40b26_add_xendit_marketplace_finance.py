"""Add Test Mode XenPlatform seller finance records."""

from alembic import op
import sqlalchemy as sa


revision = "ca71d9e40b26"
down_revision = "f6a4c82d1b09"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if "xendit_seller_finance" not in tables:
        op.create_table(
            "xendit_seller_finance",
            sa.Column("user_id", sa.Integer(), primary_key=True),
            sa.Column("shop_name", sa.Text(), nullable=False),
            sa.Column("account_status", sa.Text(), nullable=False),
            sa.Column("kyc_status", sa.Text(), nullable=False),
            sa.Column("account_mode", sa.Text(), nullable=False, server_default="test"),
            sa.Column("payout_details_ciphertext", sa.Text(), nullable=False),
            sa.Column("payout_last4", sa.Text(), nullable=False),
            sa.Column("created_at", sa.Text(), nullable=False),
            sa.Column("updated_at", sa.Text(), nullable=False),
        )

    if "xendit_marketplace_payment_groups" not in tables:
        op.create_table(
            "xendit_marketplace_payment_groups",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("reference_id", sa.Text(), nullable=False, unique=True),
            sa.Column("batch_reference_id", sa.Text(), nullable=False),
            sa.Column("seller_user_id", sa.Integer(), nullable=False),
            sa.Column("seller_account_id", sa.Text(), nullable=False),
            sa.Column("order_ids", sa.Text(), nullable=False, server_default=""),
            sa.Column("amount_minor", sa.Integer(), nullable=False),
            sa.Column("commission_rate", sa.Text(), nullable=False),
            sa.Column("commission_amount_minor", sa.Integer(), nullable=False),
            sa.Column("split_rule_id", sa.Text()),
            sa.Column("payment_request_id", sa.Text(), unique=True),
            sa.Column("payment_id", sa.Text()),
            sa.Column("checkout_url", sa.Text()),
            sa.Column("payment_status", sa.Text(), nullable=False, server_default="PENDING"),
            sa.Column("split_status", sa.Text(), nullable=False, server_default="NOT_REQUIRED"),
            sa.Column("created_at", sa.Text(), nullable=False),
            sa.Column("updated_at", sa.Text(), nullable=False),
        )
        op.create_index(
            "ix_xendit_payment_groups_seller_status",
            "xendit_marketplace_payment_groups",
            ["seller_user_id", "payment_status", "split_status"],
        )
        op.create_index(
            "ix_xendit_payment_groups_batch",
            "xendit_marketplace_payment_groups",
            ["batch_reference_id"],
        )

    if "xendit_marketplace_payouts" not in tables:
        op.create_table(
            "xendit_marketplace_payouts",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("seller_user_id", sa.Integer(), nullable=False),
            sa.Column("reference_id", sa.Text(), nullable=False, unique=True),
            sa.Column("payout_id", sa.Text(), unique=True),
            sa.Column("idempotency_key", sa.Text(), nullable=False, unique=True),
            sa.Column("amount_minor", sa.Integer(), nullable=False),
            sa.Column("status", sa.Text(), nullable=False),
            sa.Column("failure_code", sa.Text()),
            sa.Column("created_at", sa.Text(), nullable=False),
            sa.Column("updated_at", sa.Text(), nullable=False),
        )
        op.create_index(
            "ix_xendit_payouts_seller_status",
            "xendit_marketplace_payouts",
            ["seller_user_id", "status"],
        )

    if "app_settings" in tables:
        op.execute(
            sa.text(
                "INSERT INTO app_settings(setting_key, setting_value) "
                "VALUES ('xendit_commission_percent', '0') "
                "ON CONFLICT (setting_key) DO NOTHING"
            )
        )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "xendit_marketplace_payouts" in tables:
        op.drop_table("xendit_marketplace_payouts")
    if "xendit_marketplace_payment_groups" in tables:
        op.drop_table("xendit_marketplace_payment_groups")
    if "xendit_seller_finance" in tables:
        op.drop_table("xendit_seller_finance")
    if "app_settings" in tables:
        op.execute(
            sa.text(
                "DELETE FROM app_settings "
                "WHERE setting_key = 'xendit_commission_percent'"
            )
        )

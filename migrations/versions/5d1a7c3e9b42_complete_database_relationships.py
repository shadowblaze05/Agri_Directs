"""Complete database relationships for operational and lookup tables."""

from alembic import op
import sqlalchemy as sa


revision = "5d1a7c3e9b42"
down_revision = "d1f6b3a8c204"
branch_labels = None
depends_on = None


def _has_column(inspector, table_name, column_name):
    if not inspector.has_table(table_name):
        return False
    return column_name in {
        column["name"] for column in inspector.get_columns(table_name)
    }


def _has_foreign_key(inspector, table_name, constraint_name):
    if not inspector.has_table(table_name):
        return False
    return constraint_name in {
        foreign_key["name"]
        for foreign_key in inspector.get_foreign_keys(table_name)
    }


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name != "postgresql":
        raise RuntimeError("This complete-relationship migration requires PostgreSQL.")

    inspector = sa.inspect(connection)

    if inspector.has_table("app_settings"):
        if not _has_column(inspector, "app_settings", "updated_by_user_id"):
            op.add_column(
                "app_settings",
                sa.Column("updated_by_user_id", sa.Integer(), nullable=True),
            )
        if not _has_column(inspector, "app_settings", "updated_at"):
            op.add_column(
                "app_settings",
                sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            )
        inspector = sa.inspect(connection)
        if not _has_foreign_key(
            inspector,
            "app_settings",
            "fk_app_settings_updated_by_user_id_users",
        ):
            op.create_foreign_key(
                "fk_app_settings_updated_by_user_id_users",
                "app_settings",
                "users",
                ["updated_by_user_id"],
                ["id"],
                ondelete="SET NULL",
            )

    if inspector.has_table("profile_photo_challenges"):
        if not _has_column(inspector, "profile_photo_challenges", "user_id"):
            op.add_column(
                "profile_photo_challenges",
                sa.Column("user_id", sa.Integer(), nullable=True),
            )
            connection.execute(
                sa.text(
                    """
                    UPDATE profile_photo_challenges AS challenge
                    SET user_id = users.id
                    FROM users
                    WHERE users.username = challenge.username
                    """
                )
            )
        inspector = sa.inspect(connection)
        if not _has_foreign_key(
            inspector,
            "profile_photo_challenges",
            "fk_profile_photo_challenges_user_id_users",
        ):
            op.create_foreign_key(
                "fk_profile_photo_challenges_user_id_users",
                "profile_photo_challenges",
                "users",
                ["user_id"],
                ["id"],
                ondelete="CASCADE",
            )

    if inspector.has_table("tab_sessions"):
        if not _has_column(inspector, "tab_sessions", "user_id"):
            op.add_column(
                "tab_sessions",
                sa.Column("user_id", sa.Integer(), nullable=True),
            )
        inspector = sa.inspect(connection)
        if not _has_foreign_key(
            inspector,
            "tab_sessions",
            "fk_tab_sessions_user_id_users",
        ):
            op.create_foreign_key(
                "fk_tab_sessions_user_id_users",
                "tab_sessions",
                "users",
                ["user_id"],
                ["id"],
                ondelete="CASCADE",
            )
    else:
        op.create_table(
            "tab_sessions",
            sa.Column("tab_id", sa.String(length=128), primary_key=True),
            sa.Column("user_id", sa.Integer(), nullable=True),
            sa.Column("session_data", sa.Text(), nullable=False),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                name="fk_tab_sessions_user_id_users",
                ondelete="CASCADE",
            ),
        )

    finance_links = (
        (
            "xendit_seller_finance",
            "fk_xendit_seller_finance_user_id_users",
            "user_id",
        ),
        (
            "xendit_marketplace_payment_groups",
            "fk_xendit_payment_groups_seller_user_id_users",
            "seller_user_id",
        ),
        (
            "xendit_marketplace_payouts",
            "fk_xendit_payouts_seller_user_id_users",
            "seller_user_id",
        ),
    )
    inspector = sa.inspect(connection)
    for table_name, constraint_name, column_name in finance_links:
        if not inspector.has_table(table_name):
            continue
        if not _has_foreign_key(inspector, table_name, constraint_name):
            op.create_foreign_key(
                constraint_name,
                table_name,
                "users",
                [column_name],
                ["id"],
                ondelete="CASCADE",
            )

    inspector = sa.inspect(connection)
    if inspector.has_table("xendit_payment_events"):
        if not _has_column(inspector, "xendit_payment_events", "payment_group_id"):
            op.add_column(
                "xendit_payment_events",
                sa.Column("payment_group_id", sa.Integer(), nullable=True),
            )
            if inspector.has_table("xendit_marketplace_payment_groups"):
                connection.execute(
                    sa.text(
                        """
                        UPDATE xendit_payment_events AS payment_event
                        SET payment_group_id = payment_group.id
                        FROM xendit_marketplace_payment_groups AS payment_group
                        WHERE payment_group.reference_id = payment_event.reference_id
                        """
                    )
                )
        inspector = sa.inspect(connection)
        if inspector.has_table("xendit_marketplace_payment_groups") and not _has_foreign_key(
            inspector,
            "xendit_payment_events",
            "fk_xendit_payment_events_payment_group_id",
        ):
            op.create_foreign_key(
                "fk_xendit_payment_events_payment_group_id",
                "xendit_payment_events",
                "xendit_marketplace_payment_groups",
                ["payment_group_id"],
                ["id"],
                ondelete="SET NULL",
            )

    inspector = sa.inspect(connection)
    if inspector.has_table("commodity_price_units"):
        connection.execute(
            sa.text(
                "INSERT INTO commodity_price_units(unit) "
                "VALUES ('kg'), ('pc'), ('pack') "
                "ON CONFLICT(unit) DO NOTHING"
            )
        )

        unit_links = (
            ("commodities", "commodity_price_units", "default_price_unit", "fk_commodities_default_price_unit"),
            ("commodity_categories", "commodity_price_units", "default_price_unit", "fk_commodity_categories_default_price_unit"),
            ("commodity_pricing", "commodity_price_units", "price_unit", "fk_commodity_pricing_price_unit"),
            ("marketplace", "commodity_price_units", "unit", "fk_marketplace_unit"),
        )
        inspector = sa.inspect(connection)
        for table_name, _target, column_name, constraint_name in unit_links:
            if not inspector.has_table(table_name) or not _has_column(inspector, table_name, column_name):
                continue
            if not _has_foreign_key(inspector, table_name, constraint_name):
                connection.execute(
                    sa.text(
                        f"UPDATE {table_name} "
                        f"SET {column_name}='kg' "
                        f"WHERE {column_name} IS NULL "
                        f"OR NOT EXISTS ("
                        f"SELECT 1 FROM commodity_price_units "
                        f"WHERE unit={table_name}.{column_name})"
                    )
                )
                op.create_foreign_key(
                    constraint_name,
                    table_name,
                    "commodity_price_units",
                    [column_name],
                    ["unit"],
                    ondelete="RESTRICT",
                )


def downgrade():
    connection = op.get_bind()
    if connection.dialect.name != "postgresql":
        raise RuntimeError("This complete-relationship migration requires PostgreSQL.")

    inspector = sa.inspect(connection)

    constraints = (
        ("marketplace", "fk_marketplace_unit"),
        ("commodity_pricing", "fk_commodity_pricing_price_unit"),
        ("commodity_categories", "fk_commodity_categories_default_price_unit"),
        ("commodities", "fk_commodities_default_price_unit"),
        ("xendit_payment_events", "fk_xendit_payment_events_payment_group_id"),
        ("xendit_marketplace_payouts", "fk_xendit_payouts_seller_user_id_users"),
        ("xendit_marketplace_payment_groups", "fk_xendit_payment_groups_seller_user_id_users"),
        ("xendit_seller_finance", "fk_xendit_seller_finance_user_id_users"),
        ("tab_sessions", "fk_tab_sessions_user_id_users"),
        ("profile_photo_challenges", "fk_profile_photo_challenges_user_id_users"),
        ("app_settings", "fk_app_settings_updated_by_user_id_users"),
    )
    for table_name, constraint_name in constraints:
        if inspector.has_table(table_name) and _has_foreign_key(
            inspector,
            table_name,
            constraint_name,
        ):
            op.drop_constraint(constraint_name, table_name, type_="foreignkey")

    if inspector.has_table("xendit_payment_events") and _has_column(
        inspector,
        "xendit_payment_events",
        "payment_group_id",
    ):
        op.drop_column("xendit_payment_events", "payment_group_id")
    if inspector.has_table("profile_photo_challenges") and _has_column(
        inspector,
        "profile_photo_challenges",
        "user_id",
    ):
        op.drop_column("profile_photo_challenges", "user_id")
    if inspector.has_table("tab_sessions") and _has_column(
        inspector,
        "tab_sessions",
        "user_id",
    ):
        op.drop_column("tab_sessions", "user_id")
    if inspector.has_table("app_settings"):
        if _has_column(inspector, "app_settings", "updated_at"):
            op.drop_column("app_settings", "updated_at")
        if _has_column(inspector, "app_settings", "updated_by_user_id"):
            op.drop_column("app_settings", "updated_by_user_id")

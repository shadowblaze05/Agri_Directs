from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)

from .base import Column, Model


class AppSetting(Model):
    __tablename__ = "app_settings"

    setting_key = Column(String(128), primary_key=True)
    setting_value = Column(Text, nullable=False)
    updated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", name="fk_app_settings_updated_by_user_id_users", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=True,
    )


class ProfilePhotoChallenge(Model):
    __tablename__ = "profile_photo_challenges"

    challenge_hash = Column(String(64), primary_key=True)
    username = Column(String(128), nullable=False)
    user_id = Column(
        Integer,
        ForeignKey("users.id", name="fk_profile_photo_challenges_user_id_users", ondelete="CASCADE"),
        nullable=True,
    )
    expires_at = Column(String(32), nullable=False)
    consumed_at = Column(String(32), nullable=True)
    created_at = Column(String(32), nullable=False)
    movement_sequence = Column(Text, nullable=False, default="[]")
    current_stage = Column(Integer, nullable=False, default=0)
    last_stage_at = Column(String(32), nullable=True)
    failed_attempts = Column(Integer, nullable=False, default=0)


class TabSession(Model):
    __tablename__ = "tab_sessions"

    tab_id = Column(String(128), primary_key=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", name="fk_tab_sessions_user_id_users", ondelete="CASCADE"),
        nullable=True,
    )
    session_data = Column(Text, nullable=False)
    last_used_at = Column(DateTime(timezone=True), nullable=False)


class XenditSellerFinance(Model):
    __tablename__ = "xendit_seller_finance"

    user_id = Column(
        Integer,
        ForeignKey("users.id", name="fk_xendit_seller_finance_user_id_users", ondelete="CASCADE"),
        primary_key=True,
    )
    shop_name = Column(Text, nullable=False)
    account_status = Column(Text, nullable=False)
    kyc_status = Column(Text, nullable=False)
    account_mode = Column(Text, nullable=False, default="test")
    payout_details_ciphertext = Column(Text, nullable=False)
    payout_last4 = Column(Text, nullable=False)
    created_at = Column(Text, nullable=False)
    updated_at = Column(Text, nullable=False)


class XenditMarketplacePaymentGroup(Model):
    __tablename__ = "xendit_marketplace_payment_groups"

    id = Column(Integer, primary_key=True)
    reference_id = Column(String(64), nullable=False, unique=True)
    batch_reference_id = Column(String(64), nullable=False)
    seller_user_id = Column(
        Integer,
        ForeignKey("users.id", name="fk_xendit_payment_groups_seller_user_id_users", ondelete="CASCADE"),
        nullable=False,
    )
    seller_account_id = Column(String(128), nullable=False)
    order_ids = Column(Text, nullable=False, default="")
    amount_minor = Column(Integer, nullable=False)
    commission_rate = Column(Text, nullable=False)
    commission_amount_minor = Column(Integer, nullable=False)
    split_rule_id = Column(Text, nullable=True)
    payment_request_id = Column(Text, nullable=True, unique=True)
    payment_id = Column(Text, nullable=True)
    checkout_url = Column(Text, nullable=True)
    payment_status = Column(Text, nullable=False, default="PENDING")
    split_status = Column(Text, nullable=False, default="NOT_REQUIRED")
    created_at = Column(Text, nullable=False)
    updated_at = Column(Text, nullable=False)


class XenditMarketplacePayout(Model):
    __tablename__ = "xendit_marketplace_payouts"

    id = Column(Integer, primary_key=True)
    seller_user_id = Column(
        Integer,
        ForeignKey("users.id", name="fk_xendit_payouts_seller_user_id_users", ondelete="CASCADE"),
        nullable=False,
    )
    reference_id = Column(String(64), nullable=False, unique=True)
    payout_id = Column(String(128), nullable=True, unique=True)
    idempotency_key = Column(String(128), nullable=False, unique=True)
    amount_minor = Column(Integer, nullable=False)
    status = Column(Text, nullable=False)
    failure_code = Column(Text, nullable=True)
    created_at = Column(Text, nullable=False)
    updated_at = Column(Text, nullable=False)


class XenditPaymentEvent(Model):
    __tablename__ = "xendit_payment_events"

    id = Column(Integer, primary_key=True)
    reference_id = Column(String(64), nullable=False)
    payment_group_id = Column(
        Integer,
        ForeignKey(
            "xendit_marketplace_payment_groups.id",
            name="fk_xendit_payment_events_payment_group_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    order_ids = Column(Text, nullable=False, default="")
    event_name = Column(Text, nullable=False)
    result = Column(Text, nullable=False)
    session_id = Column(Text, nullable=True)
    amount = Column(Text, nullable=True)
    currency = Column(Text, nullable=True)
    received_at = Column(Text, nullable=False)

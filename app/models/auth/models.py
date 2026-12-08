from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Float,
    Integer,
    String,
    Text,
    false,
)

from ..base import Column, Model


class User(Model):
    __tablename__ = "users"

    # Primary key
    id = Column(
        Integer,
        primary_key=True
    )

    # Account information
    username = Column(
        String(128),
        unique=True,
        nullable=False
    )

    email = Column(
        String(255),
        unique=True,
        nullable=True
    )

    password = Column(
        Text,
        nullable=False
    )

    # Personal information
    first_name = Column(
        String(100),
        nullable=True
    )

    last_name = Column(
        String(100),
        nullable=True
    )

    phone_number = Column(
        String(20),
        nullable=True
    )
    xendit_seller_account_id = Column(
        String(128),
        nullable=True,
    )

    # Profile
    profile_picture = Column(
        String(255),
        nullable=True
    )
    profile_picture_public = Column(
        Boolean,
        default=False,
        server_default=false(),
        nullable=False,
    )

    location_latitude = Column(Float, nullable=True)
    location_longitude = Column(Float, nullable=True)
    location_verified = Column(Boolean, default=False, nullable=False)
    location_verified_at = Column(DateTime(timezone=True), nullable=True)
    profile_photo_captured_at = Column(DateTime(timezone=True), nullable=True)
    profile_photo_scan_verified_at = Column(DateTime(timezone=True), nullable=True)
    psgc_location = Column(String(255), nullable=True)
    geotag_location = Column(String(255), nullable=True)

    bio = Column(
        Text,
        nullable=True
    )

    # Account role and location
    role = Column(
        String(32),
        default="user",
        nullable=False
    )

    is_active = Column(
        Boolean,
        default=True,
        nullable=False
    )

    reactivate_on = Column(Date, nullable=True)

    auth_version = Column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )

    location = Column(
        String(255),
        nullable=True
    )

    saved_delivery_province = Column(String(255), nullable=True)
    saved_delivery_city = Column(String(255), nullable=True)
    saved_delivery_barangay = Column(String(255), nullable=True)
    saved_delivery_street = Column(String(255), nullable=True)
    saved_delivery_landmark = Column(String(255), nullable=True)

    # Verification
    is_verified = Column(
        Boolean,
        default=False,
        nullable=False
    )

    # Farmer reliability
    reliability_score = Column(
        Float
    )

    reliability_status = Column(
        String(64),
        default="Not Yet Rated"
    )

    completed_transactions = Column(
        Integer,
        default=0
    )

    cancelled_transactions = Column(
        Integer,
        default=0
    )

    total_transactions = Column(
        Integer,
        default=0
    )

    # Timestamps
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )


class PasswordResetToken(Model):
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    token = Column(Text, unique=True)
    expires_at = Column(Text)
    created_at = Column(Text)
    used_at = Column(Text)
    attempt_count = Column(Integer, nullable=False, default=0)
    purpose = Column(String(32), nullable=False, default="password_reset")

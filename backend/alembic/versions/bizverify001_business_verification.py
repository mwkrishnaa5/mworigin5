"""Extend the existing seller verification workflow.

Revision ID: bizverify001
Revises: 667daf571701
"""

from alembic import op
import sqlalchemy as sa

revision = "bizverify001"
down_revision = "667daf571701"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("phone_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("phone_verified_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table("verification_requests") as batch:
        batch.alter_column(
            "status",
            existing_type=sa.String(length=20),
            type_=sa.String(length=40),
            existing_nullable=False,
        )
        batch.add_column(sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("onboarding_status", sa.String(length=40), nullable=False, server_default="draft"))
        batch.add_column(sa.Column("registration_status", sa.String(length=30), nullable=False, server_default=""))
        batch.add_column(sa.Column("registration_identifier_type", sa.String(length=30), nullable=False, server_default=""))
        batch.add_column(sa.Column("registration_identifier_ciphertext", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("application_data_ciphertext", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("gst_match_status", sa.String(length=40), nullable=False, server_default="api_unavailable"))
        batch.add_column(sa.Column("ownership_status", sa.String(length=30), nullable=False, server_default="pending"))
        batch.add_column(sa.Column("ownership_method", sa.String(length=40), nullable=False, server_default=""))
        batch.add_column(sa.Column("business_email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("business_phone_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("provider_name", sa.String(length=100), nullable=False, server_default=""))
        batch.add_column(sa.Column("provider_lookup_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        "UPDATE verification_requests SET created_at = submitted_at, updated_at = submitted_at "
        "WHERE created_at IS NULL OR updated_at IS NULL"
    )
    op.execute(
        """
        UPDATE verification_requests
        SET onboarding_status = CASE lower(status)
            WHEN 'pending' THEN 'submitted_for_review'
            WHEN 'under_review' THEN 'under_admin_review'
            WHEN 'approved' THEN 'approved'
            WHEN 'verified' THEN 'approved'
            WHEN 'rejected' THEN 'rejected'
            WHEN 'declined' THEN 'rejected'
            ELSE onboarding_status
        END
        WHERE onboarding_status = 'draft'
        """
    )

    op.create_table(
        "verification_lookups",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("verification_id", sa.String(length=36), sa.ForeignKey("verification_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_name", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("response_ciphertext", sa.Text(), nullable=False, server_default=""),
        sa.Column("match_results", sa.JSON(), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_verification_lookups_application", "verification_lookups", ["verification_id", "retrieved_at"])

    op.create_table(
        "verification_otps",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("verification_id", sa.String(length=36), sa.ForeignKey("verification_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("target_hash", sa.String(length=64), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivery_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_verification_otps_user", "verification_otps", ["user_id", "channel", "created_at"])

    op.create_table(
        "verification_ownership_attempts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("verification_id", sa.String(length=36), sa.ForeignKey("verification_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("method", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_verification_ownership_application", "verification_ownership_attempts", ["verification_id", "attempted_at"])

    op.create_table(
        "verification_documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("verification_id", sa.String(length=36), sa.ForeignKey("verification_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seller_id", sa.String(length=36), sa.ForeignKey("sellers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_type", sa.String(length=40), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=80), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("scan_status", sa.String(length=30), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_verification_documents_application", "verification_documents", ["verification_id", "uploaded_at"])
    op.create_index("ix_verification_documents_seller", "verification_documents", ["seller_id", "uploaded_at"])

    op.create_table(
        "verification_consents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("verification_id", sa.String(length=36), sa.ForeignKey("verification_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("consent_type", sa.String(length=40), nullable=False),
        sa.Column("text_version", sa.String(length=40), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_verification_consents_application", "verification_consents", ["verification_id", "granted_at"])

    op.create_table(
        "verification_history",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("verification_id", sa.String(length=36), sa.ForeignKey("verification_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("from_status", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("to_status", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_verification_history_application", "verification_history", ["verification_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_verification_history_application", table_name="verification_history")
    op.drop_table("verification_history")
    op.drop_index("ix_verification_ownership_application", table_name="verification_ownership_attempts")
    op.drop_table("verification_ownership_attempts")
    op.drop_index("ix_verification_consents_application", table_name="verification_consents")
    op.drop_table("verification_consents")
    op.drop_index("ix_verification_documents_seller", table_name="verification_documents")
    op.drop_index("ix_verification_documents_application", table_name="verification_documents")
    op.drop_table("verification_documents")
    op.drop_index("ix_verification_otps_user", table_name="verification_otps")
    op.drop_table("verification_otps")
    op.drop_index("ix_verification_lookups_application", table_name="verification_lookups")
    op.drop_table("verification_lookups")
    with op.batch_alter_table("verification_requests") as batch:
        for column in (
            "provider_lookup_at", "provider_name", "business_phone_verified",
            "business_email_verified", "ownership_method", "ownership_status",
            "gst_match_status", "application_data_ciphertext",
            "registration_identifier_ciphertext", "registration_identifier_type",
            "registration_status", "onboarding_status", "updated_at", "created_at",
        ):
            batch.drop_column(column)
        batch.alter_column(
            "status",
            existing_type=sa.String(length=40),
            type_=sa.String(length=20),
            existing_nullable=False,
        )
    with op.batch_alter_table("users") as batch:
        batch.drop_column("phone_verified_at")
        batch.drop_column("phone_verified")
        batch.drop_column("email_verified_at")
        batch.drop_column("email_verified")

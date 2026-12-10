"""Persist immutable tenant-scoped deployment artifact attestations."""
from alembic import op
import sqlalchemy as sa

revision = "0013_deployment_attestations"
down_revision = "0012_deployment_jobs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cloud_deployment_attestations",
        sa.Column("attestation_id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("artifact_sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("content_type", sa.String(256), nullable=False),
        sa.Column("builder_id", sa.String(128), nullable=False),
        sa.Column("source_revision", sa.String(256), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("key_id", sa.String(64), nullable=False),
        sa.Column("signature", sa.String(128), nullable=False),
        sa.UniqueConstraint("attestation_id", "tenant_id", name="uq_cloud_deployment_attestations_id_tenant"),
        sa.CheckConstraint("size_bytes > 0", name="ck_cloud_deployment_attestations_positive_size"),
    )
    op.create_index(
        "ix_cloud_deployment_attestations_artifact",
        "cloud_deployment_attestations",
        ["tenant_id", "artifact_sha256", "created_at"],
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE cloud_deployment_attestations ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE cloud_deployment_attestations FORCE ROW LEVEL SECURITY")
        op.execute("""
            CREATE POLICY cloud_deployment_attestations_tenant_policy
            ON cloud_deployment_attestations
            USING (tenant_id = current_setting('app.tenant_id', true))
            WITH CHECK (tenant_id = current_setting('app.tenant_id', true))
        """)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS cloud_deployment_attestations_tenant_policy ON cloud_deployment_attestations")
    op.drop_index("ix_cloud_deployment_attestations_artifact", table_name="cloud_deployment_attestations")
    op.drop_table("cloud_deployment_attestations")

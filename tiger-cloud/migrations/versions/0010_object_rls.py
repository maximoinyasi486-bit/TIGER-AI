"""Enable row-level tenant security for object metadata.

Revision ID: 0010_object_rls
Revises: 0009_object_metadata
"""
from alembic import op

revision = "0010_object_rls"
down_revision = "0009_object_metadata"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE cloud_objects ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE cloud_objects FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tiger_tenant_isolation ON cloud_objects "
        "USING (tenant_id = current_setting('app.tenant_id', true)) "
        "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
    )


def downgrade():
    op.execute("DROP POLICY IF EXISTS tiger_tenant_isolation ON cloud_objects")
    op.execute("ALTER TABLE cloud_objects NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE cloud_objects DISABLE ROW LEVEL SECURITY")

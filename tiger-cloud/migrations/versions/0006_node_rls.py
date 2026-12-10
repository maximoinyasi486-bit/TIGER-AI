"""Apply tenant row-level security to cloud node inventory.

Revision ID: 0006_node_rls
Revises: 0005_node_inventory
"""
from alembic import op

revision = "0006_node_rls"
down_revision = "0005_node_inventory"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE cloud_nodes ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE cloud_nodes FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tiger_tenant_isolation ON cloud_nodes "
        "USING (tenant_id = current_setting('app.tenant_id', true)) "
        "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
    )


def downgrade():
    op.execute("DROP POLICY IF EXISTS tiger_tenant_isolation ON cloud_nodes")
    op.execute("ALTER TABLE cloud_nodes NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE cloud_nodes DISABLE ROW LEVEL SECURITY")

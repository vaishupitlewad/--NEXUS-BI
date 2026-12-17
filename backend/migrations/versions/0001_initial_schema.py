"""Create NEXUS BI application tables."""
from alembic import op
import main

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    main.Base.metadata.create_all(bind=op.get_bind())

def downgrade():
    # Preserve user data. Schema rollback is intentionally a no-op.
    pass

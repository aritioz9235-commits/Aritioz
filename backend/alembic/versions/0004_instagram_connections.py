"""add encrypted Instagram Professional connections

Revision ID: 0004_instagram_connections
Revises: 0003_local_jwt_auth
"""
from alembic import op

revision = "0004_instagram_connections"
down_revision = "0003_local_jwt_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE IF NOT EXISTS instagram_connections (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      user_id uuid NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
      instagram_account_id varchar(100) NOT NULL UNIQUE,
      username varchar(100) NOT NULL,
      profile_picture_url varchar(2048),
      encrypted_access_token text NOT NULL,
      token_expires_at timestamptz,
      granted_permissions jsonb NOT NULL DEFAULT '[]'::jsonb,
      status varchar(30) NOT NULL DEFAULT 'connected',
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now()
    )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_instagram_connections_status ON instagram_connections(status)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS instagram_connections")

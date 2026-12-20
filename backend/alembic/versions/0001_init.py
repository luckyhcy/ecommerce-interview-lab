"""初始表结构与模型保持同一份 metadata，避免手写 DDL 和 ORM 两套真相。

revision id: 0001_init
"""

from alembic import op

from app.db import Base
import app.models  # noqa: F401

revision = "0001_init"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind())

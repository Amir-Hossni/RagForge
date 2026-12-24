"""add celery task executions table

Revision ID: 1abcf810dd90
Revises: 72989f929bc6
Create Date: 2026-12-17 17:35:17.938122

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '1abcf810dd90'
down_revision: Union[str, Sequence[str], None] = '72989f929bc6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
"""agrega madre_externa y padre_externo en animales para genealogia

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-01 21:50:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'e5f6a7b8c9d0'
down_revision = 'd4e5f6a7b8c9'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'animales',
        sa.Column('madre_externa', sa.String(length=150), nullable=True),
        schema='agrotech',
    )
    op.add_column(
        'animales',
        sa.Column('padre_externo', sa.String(length=150), nullable=True),
        schema='agrotech',
    )


def downgrade():
    op.drop_column('animales', 'padre_externo', schema='agrotech')
    op.drop_column('animales', 'madre_externa', schema='agrotech')

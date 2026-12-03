"""agrega domicilio y propietario a ranchos

Revision ID: b2c3d4e5f6a7
Revises: e595e102f129
Create Date: 2026-11-30 22:35:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'b2c3d4e5f6a7'
down_revision = 'e595e102f129'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'ranchos',
        sa.Column('domicilio', sa.String(length=255), nullable=True),
        schema='agrotech',
    )
    op.add_column(
        'ranchos',
        sa.Column('propietario', sa.String(length=150), nullable=True),
        schema='agrotech',
    )


def downgrade():
    op.drop_column('ranchos', 'propietario', schema='agrotech')
    op.drop_column('ranchos', 'domicilio', schema='agrotech')

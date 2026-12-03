"""agrega campeonatos, restriccion unica en siniiga y razas completas

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-11-30 23:05:00.000000
"""
import uuid

from alembic import op
import sqlalchemy as sa


revision = 'd4e5f6a7b8c9'
down_revision = 'c3d4e5f6a7b8'
branch_labels = None
depends_on = None

_RAZAS_NUEVAS = ['Pelifolk', 'Charollais', 'Dorset']


def _uuid_raza(nombre: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f'agrotech/razas/{nombre}')


def upgrade():
    op.add_column(
        'animales',
        sa.Column('campeonatos', sa.Text(), nullable=True),
        schema='agrotech',
    )
    op.create_unique_constraint(
        'uq_animales_siniiga',
        'animales',
        ['siniiga'],
        schema='agrotech',
    )
    for nombre in _RAZAS_NUEVAS:
        rid = str(_uuid_raza(nombre))
        op.execute(
            f"INSERT INTO agrotech.razas (raza_id, nombre) VALUES ('{rid}', '{nombre}') "
            f"ON CONFLICT (nombre) DO NOTHING"
        )


def downgrade():
    op.drop_constraint('uq_animales_siniiga', 'animales', schema='agrotech', type_='unique')
    op.drop_column('animales', 'campeonatos', schema='agrotech')

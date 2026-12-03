"""agrega permisos granulares a usuarios para cuentas rama

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-11-30 22:50:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'c3d4e5f6a7b8'
down_revision = 'b2c3d4e5f6a7'
branch_labels = None
depends_on = None


def upgrade():
    for col in ('permiso_ver', 'permiso_capturar', 'permiso_editar', 'permiso_exportar'):
        op.add_column(
            'usuarios',
            sa.Column(col, sa.Boolean(), server_default=sa.true(), nullable=False),
            schema='agrotech',
        )


def downgrade():
    for col in ('permiso_exportar', 'permiso_editar', 'permiso_capturar', 'permiso_ver'):
        op.drop_column('usuarios', col, schema='agrotech')

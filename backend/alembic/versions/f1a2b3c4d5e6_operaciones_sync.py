"""tabla operaciones_sync para la sincronizacion offline (AWS-06)

Revision ID: f1a2b3c4d5e6
Revises: e5f6a7b8c9d0
Create Date: 2026-12-03 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'f1a2b3c4d5e6'
down_revision = 'e5f6a7b8c9d0'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'operaciones_sync',
        sa.Column('operacion_id', sa.Uuid(), nullable=False),
        sa.Column('rancho_id', sa.Uuid(), nullable=False),
        sa.Column('usuario_id', sa.Uuid(), nullable=False),
        sa.Column('tipo', sa.String(length=50), nullable=False),
        sa.Column('estado', sa.String(length=20), nullable=False),
        sa.Column('motivo', sa.Text(), nullable=True),
        sa.Column('datos', sa.JSON(), nullable=False),
        sa.Column('capturada_en', sa.DateTime(timezone=True), nullable=True),
        sa.Column('recibida_en', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint(
            "estado IN ('aplicada', 'rechazada', 'en_revision')",
            name='ck_operaciones_sync_estado'),
        sa.ForeignKeyConstraint(['rancho_id'], ['agrotech.ranchos.rancho_id']),
        sa.ForeignKeyConstraint(['usuario_id'], ['agrotech.usuarios.usuario_id']),
        sa.PrimaryKeyConstraint('operacion_id'),
        schema='agrotech',
    )
    op.create_index(
        'ix_agrotech_operaciones_sync_rancho_id', 'operaciones_sync', ['rancho_id'],
        unique=False, schema='agrotech')
    op.create_index(
        'ix_agrotech_operaciones_sync_usuario_id', 'operaciones_sync', ['usuario_id'],
        unique=False, schema='agrotech')


def downgrade():
    op.drop_index('ix_agrotech_operaciones_sync_usuario_id', table_name='operaciones_sync', schema='agrotech')
    op.drop_index('ix_agrotech_operaciones_sync_rancho_id', table_name='operaciones_sync', schema='agrotech')
    op.drop_table('operaciones_sync', schema='agrotech')

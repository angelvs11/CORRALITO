"""nacimiento_id en animales y siniiga unico

Revision ID: e6f7a8b9c0d1
Revises: d4e5f6a7b8c9
"""
from alembic import op
import sqlalchemy as sa

revision = 'e6f7a8b9c0d1'
down_revision = 'd4e5f6a7b8c9'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('animales', sa.Column('nacimiento_id', sa.Uuid(), nullable=True), schema='agrotech')
    op.create_foreign_key('fk_animales_nacimiento_id', 'animales', 'nacimientos', ['nacimiento_id'], ['nacimiento_id'],
                          source_schema='agrotech', referent_schema='agrotech')
    op.create_index('ix_agrotech_animales_nacimiento_id', 'animales', ['nacimiento_id'], schema='agrotech')
    op.drop_index('ix_agrotech_animales_siniiga', table_name='animales', schema='agrotech')
    op.create_index('ix_agrotech_animales_siniiga', 'animales', ['siniiga'], unique=True, schema='agrotech')


def downgrade():
    op.drop_index('ix_agrotech_animales_siniiga', table_name='animales', schema='agrotech')
    op.create_index('ix_agrotech_animales_siniiga', 'animales', ['siniiga'], schema='agrotech')
    op.drop_index('ix_agrotech_animales_nacimiento_id', table_name='animales', schema='agrotech')
    op.drop_constraint('fk_animales_nacimiento_id', 'animales', schema='agrotech', type_='foreignkey')
    op.drop_column('animales', 'nacimiento_id', schema='agrotech')

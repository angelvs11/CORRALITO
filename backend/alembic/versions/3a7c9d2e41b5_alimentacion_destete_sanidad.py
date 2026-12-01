"""alimentacion, destete y sanidad (ALI-01, ALI-02, SAN-01)

- ingredientes.tipo (grano, forraje, proteico, subproducto, mineral) y siembra
  del catalogo de granos y forrajes con su % de proteina fijo.
- formulas.etapa y formulas.proteina_objetivo_pct (una formula por etapa y rancho).
- eventos_sanitarios.via_aplicacion y eventos_sanitarios.dias_retiro.

Revision ID: 3a7c9d2e41b5
Revises: e595e102f129
Create Date: 2026-12-01 10:00:00
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = '3a7c9d2e41b5'
down_revision = 'e595e102f129'
branch_labels = None
depends_on = None

ESQUEMA = 'agrotech'

# Copia congelada de app/services/alimentacion.py:INGREDIENTES_BASE (las
# migraciones no importan codigo de la app). UUID deterministas (uuid5).
_INGREDIENTES = [
    ('Maíz amarillo grano', 9.0, 'grano'),
    ('Sorgo grano', 10.0, 'grano'),
    ('Cebada grano', 11.5, 'grano'),
    ('Trigo grano', 13.0, 'grano'),
    ('Avena grano', 11.5, 'grano'),
    ('Heno de alfalfa', 17.0, 'forraje'),
    ('Heno de avena', 8.5, 'forraje'),
    ('Rastrojo de maíz', 4.5, 'forraje'),
    ('Paja de trigo', 3.5, 'forraje'),
    ('Heno de zacate', 8.0, 'forraje'),
    ('Pasta de soya', 46.0, 'proteico'),
    ('Pasta de canola', 36.0, 'proteico'),
    ('Harinolina', 41.0, 'proteico'),
    ('Granos secos de destilería (DDGS)', 27.0, 'proteico'),
    ('Salvado de trigo', 15.5, 'subproducto'),
    ('Cascarilla de soya', 11.0, 'subproducto'),
    ('Melaza de caña', 3.0, 'subproducto'),
    ('Premezcla mineral', 0.0, 'mineral'),
]


def _uuid(nombre):
    """UUID estable del ingrediente (igual a services.alimentacion.uuid_ingrediente)."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f'agrotech/ingredientes/{nombre}')


def upgrade():
    op.add_column('ingredientes', sa.Column('tipo', sa.String(length=20), nullable=True), schema=ESQUEMA)
    op.create_check_constraint(
        'ck_ingredientes_tipo', 'ingredientes',
        "tipo IS NULL OR tipo IN ('grano', 'forraje', 'proteico', 'subproducto', 'mineral')",
        schema=ESQUEMA)

    op.add_column('formulas', sa.Column('etapa', sa.String(length=20), nullable=True), schema=ESQUEMA)
    op.add_column('formulas', sa.Column('proteina_objetivo_pct', sa.Numeric(5, 2), nullable=True),
                  schema=ESQUEMA)
    op.create_unique_constraint('uq_formulas_rancho_etapa', 'formulas', ['rancho_id', 'etapa'], schema=ESQUEMA)
    op.create_check_constraint(
        'ck_formulas_etapa', 'formulas',
        "etapa IS NULL OR etapa IN ('lactancia', 'crecimiento', 'desarrollo', 'engorda', 'mantenimiento')",
        schema=ESQUEMA)
    op.create_check_constraint(
        'ck_formulas_proteina_objetivo_pct', 'formulas',
        'proteina_objetivo_pct IS NULL OR proteina_objetivo_pct BETWEEN 0 AND 100',
        schema=ESQUEMA)

    op.add_column('eventos_sanitarios', sa.Column('via_aplicacion', sa.String(length=20), nullable=True),
                  schema=ESQUEMA)
    op.add_column('eventos_sanitarios', sa.Column('dias_retiro', sa.Integer(), nullable=True), schema=ESQUEMA)
    op.create_check_constraint(
        'ck_eventos_sanitarios_dias_retiro_no_negativo', 'eventos_sanitarios',
        'dias_retiro IS NULL OR dias_retiro >= 0', schema=ESQUEMA)
    op.create_check_constraint(
        'ck_eventos_sanitarios_via_aplicacion', 'eventos_sanitarios',
        "via_aplicacion IS NULL OR via_aplicacion IN "
        "('subcutanea', 'intramuscular', 'oral', 'topica', 'intranasal', 'otra')",
        schema=ESQUEMA)

    tabla = sa.table(
        'ingredientes',
        sa.column('ingrediente_id', sa.Uuid()), sa.column('nombre', sa.String()),
        sa.column('proteina_pct', sa.Numeric(5, 2)), sa.column('tipo', sa.String()),
        schema=ESQUEMA)
    op.bulk_insert(tabla, [
        {'ingrediente_id': _uuid(n), 'nombre': n, 'proteina_pct': p, 'tipo': t}
        for n, p, t in _INGREDIENTES
    ])


def downgrade():
    ids = ', '.join(f"'{_uuid(n)}'" for n, _, _ in _INGREDIENTES)
    # Solo se borran los ingredientes sembrados que no usa ninguna formula ni precio
    op.execute(
        f'DELETE FROM {ESQUEMA}.ingredientes WHERE ingrediente_id IN ({ids}) '
        f'AND ingrediente_id NOT IN (SELECT ingrediente_id FROM {ESQUEMA}.formulas_ingredientes) '
        f'AND ingrediente_id NOT IN (SELECT ingrediente_id FROM {ESQUEMA}.precios_ingredientes)')
    op.drop_constraint('ck_eventos_sanitarios_via_aplicacion', 'eventos_sanitarios', schema=ESQUEMA)
    op.drop_constraint('ck_eventos_sanitarios_dias_retiro_no_negativo', 'eventos_sanitarios', schema=ESQUEMA)
    op.drop_column('eventos_sanitarios', 'dias_retiro', schema=ESQUEMA)
    op.drop_column('eventos_sanitarios', 'via_aplicacion', schema=ESQUEMA)
    op.drop_constraint('ck_formulas_proteina_objetivo_pct', 'formulas', schema=ESQUEMA)
    op.drop_constraint('ck_formulas_etapa', 'formulas', schema=ESQUEMA)
    op.drop_constraint('uq_formulas_rancho_etapa', 'formulas', schema=ESQUEMA)
    op.drop_column('formulas', 'proteina_objetivo_pct', schema=ESQUEMA)
    op.drop_column('formulas', 'etapa', schema=ESQUEMA)
    op.drop_constraint('ck_ingredientes_tipo', 'ingredientes', schema=ESQUEMA)
    op.drop_column('ingredientes', 'tipo', schema=ESQUEMA)

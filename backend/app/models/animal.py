"""Modelo Animal: ficha del ovino (resena / acta de nacimiento) y genealogia. Nunca se borra."""
import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

SEXOS = ('hembra', 'macho')
ESTADOS = ('activo', 'vendido', 'muerto', 'desecho')
MOTIVOS_INGRESO = ('compra', 'nacimiento', 'reingreso', 'transferencia')
RAZAS_INICIALES = (
    'Dorper',
    'Pelifolk',
    'Pelibuey',
    'Katahdin',
    'Blackbelly',
    'Suffolk',
    'Charollais',
    'Hampshire',
    'Dorset',
    'Cruza',
    'Otra',
)


class Animal(Base):
    """Ovino del rancho. folio, arete y siniiga son campos de negocio, no llaves."""

    __tablename__ = 'animales'
    __table_args__ = (
        UniqueConstraint('rancho_id', 'folio', name='uq_animales_rancho_folio'),
        UniqueConstraint('rancho_id', 'arete', name='uq_animales_rancho_arete'),
        UniqueConstraint('siniiga', name='uq_animales_siniiga'),
        CheckConstraint("sexo IN ('hembra', 'macho')", name='ck_animales_sexo'),
        CheckConstraint(
            "estado IN ('activo', 'vendido', 'muerto', 'desecho')", name='ck_animales_estado'),
        CheckConstraint(
            'madre_id IS NULL OR madre_id <> animal_id', name='ck_animales_no_es_su_madre'),
        CheckConstraint(
            'padre_id IS NULL OR padre_id <> animal_id', name='ck_animales_no_es_su_padre'),
        CheckConstraint(
            'fecha_baja IS NULL OR fecha_nacimiento IS NULL OR fecha_baja >= fecha_nacimiento',
            name='ck_animales_baja_despues_de_nacer'),
    )

    animal_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    rancho_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('ranchos.rancho_id'), index=True)
    corral_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('corrales.corral_id'), nullable=True)
    raza_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('razas.raza_id'), nullable=True)
    nacimiento_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('nacimientos.nacimiento_id'), nullable=True, index=True)
    folio: Mapped[str] = mapped_column(String(50))
    arete: Mapped[str | None] = mapped_column(String(50))
    siniiga: Mapped[str | None] = mapped_column(String(50), unique=True, index=True)
    sexo: Mapped[str] = mapped_column(String(10))
    color: Mapped[str | None] = mapped_column(String(50))
    fecha_nacimiento: Mapped[date | None] = mapped_column(Date)

    # Genealogia: progenitores internos (FK) o externos (nombre/folio fuera del rancho)
    madre_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('animales.animal_id'), nullable=True, index=True)
    padre_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('animales.animal_id'), nullable=True, index=True)
    madre_externa: Mapped[str | None] = mapped_column(String(150))
    padre_externo: Mapped[str | None] = mapped_column(String(150))

    # Tres columnas separadas (regla de AGENTS.md)
    estado: Mapped[str] = mapped_column(String(10), default='activo', server_default=text("'activo'"))
    etapa: Mapped[str | None] = mapped_column(String(30))  # etapa de vida
    estado_reproductivo: Mapped[str | None] = mapped_column(String(30))  # lactancia, etc.

    criador: Mapped[str | None] = mapped_column(String(150))
    propietario: Mapped[str | None] = mapped_column(String(150))
    motivo_ingreso: Mapped[str | None] = mapped_column(String(100))
    foto_url: Mapped[str | None] = mapped_column(String(500))
    campeonatos: Mapped[str | None] = mapped_column(Text)

    fecha_baja: Mapped[date | None] = mapped_column(Date)
    motivo_baja_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey('motivos_baja.motivo_baja_id'), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    rancho = relationship('Rancho')
    corral = relationship('Corral')
    raza = relationship('Raza')
    nacimiento = relationship('Nacimiento', foreign_keys=[nacimiento_id])
    motivo_baja = relationship('MotivoBaja')
    madre = relationship('Animal', foreign_keys=[madre_id], remote_side=[animal_id])
    padre = relationship('Animal', foreign_keys=[padre_id], remote_side=[animal_id])

"""Esquemas Pydantic del resumen de costos, ingresos y utilidad del rancho (IND-05)."""
import uuid
from datetime import date

from pydantic import BaseModel


class EtapaCostoSalida(BaseModel):
    """Una fila de la tabla F de la hoja Ciclo: consumo y costo de una etapa."""
    clave: str
    etapa: str
    categoria: str
    animales: float
    dias: float
    kg_ms_dia: float
    kg_ms: float
    kg_tco: float
    precio_kg: float | None = None
    costo: float | None = None


class TotalCicloSalida(BaseModel):
    """Fila TOTAL de la tabla F."""
    kg_ms: float
    kg_tco: float
    costo: float | None = None


class PrecioCategoriaSalida(BaseModel):
    """Consumo y precio usado para una categoria (de su formula o de referencia)."""
    clave: str
    nombre: str
    kg_ms_dia: float
    ms_dieta: float
    precio_kg: float | None = None
    fuente: str


class VentaSalida(BaseModel):
    """Venta registrada en Bajas con sus kg e ingreso."""
    animal_id: uuid.UUID
    folio: str
    fecha: date
    comprador: str | None = None
    kg: float | None = None
    ingreso: float | None = None
    precio_pie_kg: float | None = None
    estimado: bool


class ProyectadoSalida(BaseModel):
    """Seccion G del Excel: ingresos proyectados del ciclo y margen sobre alimento."""
    kg_corderos: float
    ingreso_corderos: float
    kg_desecho: float
    ingreso_desecho: float
    ingresos: float
    margen: float | None = None


class CostosSalida(BaseModel):
    """Costos de alimentacion, ingresos y utilidad del rancho activo."""
    desde: date
    hasta: date
    dias_periodo: int
    vientres: int
    intervalo_dias: float
    etapas: list[EtapaCostoSalida]
    total_ciclo: TotalCicloSalida
    precios_por_categoria: list[PrecioCategoriaSalida]
    costo_alimentacion_periodo: float | None = None
    ventas: list[VentaSalida]
    ventas_sin_datos: int
    proyectado: ProyectadoSalida
    ingresos: float | None = None
    costo_alimentacion: float | None = None
    otros_costos: float
    utilidad: float | None = None
    solo_alimentacion: bool
    aviso: str | None = None
    pregunta_asesores: str

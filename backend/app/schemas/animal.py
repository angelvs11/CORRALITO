"""Esquemas Pydantic para ficha individual, inventario y genealogia (CORE-06 / CORE-07 / CORE-08)."""
import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field


class AnimalEntrada(BaseModel):
    """Datos de alta o edicion de la ficha individual de un ovino."""
    folio: str = Field(..., min_length=1, max_length=50)
    arete: str | None = Field(default=None, max_length=50)
    siniiga: str | None = Field(default=None, max_length=50)
    raza_id: uuid.UUID | None = None
    corral_id: uuid.UUID | None = None
    sexo: str = Field(..., pattern='^(hembra|macho)$')
    color: str | None = Field(default=None, max_length=50)
    fecha_nacimiento: date | None = None
    madre_id: uuid.UUID | None = None
    padre_id: uuid.UUID | None = None
    madre_externa: str | None = Field(default=None, max_length=150)
    padre_externo: str | None = Field(default=None, max_length=150)
    etapa: str | None = Field(default=None, max_length=30)
    estado_reproductivo: str | None = Field(default=None, max_length=30)
    motivo_ingreso: str | None = Field(default=None, max_length=100)
    criador: str | None = Field(default=None, max_length=150)
    propietario: str | None = Field(default=None, max_length=150)
    foto_url: str | None = Field(default=None, max_length=500)
    campeonatos: str | None = None


class AnimalVinculoSalida(BaseModel):
    """Enlace ligero de parentesco (madre, padre o cria) para navegacion bidireccional."""
    animal_id: uuid.UUID
    folio: str
    arete: str | None = None
    siniiga: str | None = None
    sexo: str
    raza_nombre: str | None = None
    fecha_nacimiento: date | None = None
    estado: str
    otro_progenitor_etiqueta: str | None = None


class AnimalFichaSalida(BaseModel):
    """Ficha individual completa (acta de nacimiento) con edad calculada, padres y crias."""
    animal_id: uuid.UUID
    rancho_id: uuid.UUID
    corral_id: uuid.UUID | None = None
    corral_nombre: str | None = None
    folio: str
    arete: str | None = None
    siniiga: str | None = None
    raza_id: uuid.UUID | None = None
    raza_nombre: str | None = None
    sexo: str
    color: str | None = None
    fecha_nacimiento: date | None = None
    edad_meses: int | None = None
    edad_dias: int | None = None
    edad_texto: str
    madre_id: uuid.UUID | None = None
    madre_externa: str | None = None
    madre_etiqueta: str
    madre_navegable: bool = False
    padre_id: uuid.UUID | None = None
    padre_externo: str | None = None
    padre_etiqueta: str
    padre_navegable: bool = False
    crias: list[AnimalVinculoSalida] = Field(default_factory=list)
    estado: str
    etapa: str | None = None
    estado_reproductivo: str | None = None
    motivo_ingreso: str | None = None
    criador: str | None = None
    propietario: str | None = None
    foto_url: str | None = None
    campeonatos: str | None = None
    creado_en: datetime | None = None

    model_config = {'from_attributes': True}


class NodoAncestroSalida(BaseModel):
    """Nodo de un progenitor dentro del arbol genealogico de 3 generaciones."""
    rol_parentesco: str
    linea: str  # 'paterna' o 'materna'
    sexo: str   # 'macho' o 'hembra'
    tipo: str   # 'interno', 'externo' o 'desconocido'
    animal_id: uuid.UUID | None = None
    navegable: bool = False
    etiqueta_principal: str
    etiqueta_secundaria: str | None = None
    siniiga: str | None = None
    raza_nombre: str | None = None


class ArbolGenealogicoSalida(BaseModel):
    """Certificado genealogico de 3 generaciones (padres, abuelos, bisabuelos) y crias."""
    ejemplar: AnimalFichaSalida
    generaciones: int = 3
    padres: list[NodoAncestroSalida]
    abuelos: list[NodoAncestroSalida]
    bisabuelos: list[NodoAncestroSalida]
    crias: list[AnimalVinculoSalida]


class AnimalInventarioItem(BaseModel):
    """Elemento ligero de inventario para carga rapida con cientos de animales."""
    animal_id: uuid.UUID
    folio: str
    arete: str | None = None
    siniiga: str | None = None
    sexo: str
    categoria: str
    raza_nombre: str | None = None
    corral_id: uuid.UUID | None = None
    corral_nombre: str | None = None
    etapa: str | None = None
    estado_reproductivo: str | None = None
    edad_texto: str


class ContadoresInventarioSalida(BaseModel):
    """Contadores de animales activos por categoria arriba de cada pestana."""
    hembras: int
    sementales: int
    crias: int
    total_activos: int


class InventarioPaginadoSalida(BaseModel):
    """Respuesta paginada del inventario del rebano."""
    categoria: str
    contadores: ContadoresInventarioSalida
    pagina: int
    por_pagina: int
    total: int
    total_paginas: int
    items: list[AnimalInventarioItem]

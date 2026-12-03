"""Seguridad compartida: aislamiento de datos por rancho y encabezados HTTP.

REGLA PARA TODOS LOS ROUTERS: ningun endpoint lee o modifica datos de un rancho
sin pasar por estas funciones. Un productor o trabajador solo ve SU rancho; la
Asociacion y el Tecnico ven los ranchos que tengan asignados.

    from app.core.seguridad import filtrar_por_rancho, obtener_del_rancho, exigir_rancho

    # listar
    consulta = filtrar_por_rancho(select(Animal), Animal, usuario)
    animales = db.scalars(consulta).all()

    # ver / editar uno (404 si no existe O si es de otro rancho)
    animal = obtener_del_rancho(db, Animal, animal_id, usuario)

    # crear: el rancho_id que manda el formulario debe ser uno permitido
    exigir_rancho(usuario, datos.rancho_id)

`usuario` es el usuario en sesion (CORE-02). Solo se usan tres atributos:
`rol`, `rancho_id` (su rancho) y, para Asociacion/Tecnico, `ranchos_ids`
(lista de ranchos que puede ver).
"""
from fastapi import HTTPException

ROLES_MULTIRANCHO = frozenset({'asociacion', 'tecnico'})

# Tablas que NO llevan rancho_id a proposito. Cualquier otra tabla debe
# tenerlo (lo revisa tests/test_seguridad.py). Si agregas un catalogo global,
# agregalo aqui y explica por que en el PR.
TABLAS_SIN_RANCHO = frozenset({
    'asociaciones',
    'ranchos',  # su llave primaria ES el rancho
    'usuarios',  # tiene rancho_id opcional: la Asociacion no pertenece a un rancho
    'ingredientes',  # catalogo global (% de proteina fijo)
    'razas',
    'tipos_evento_sanitario',
    'motivos_baja',
    'tipos_parto',
    'alembic_version',
})


def ranchos_permitidos(usuario):
    """Conjunto de rancho_id que el usuario puede ver o modificar."""
    if usuario is None:
        return frozenset()
    if getattr(usuario, 'rol', None) in ROLES_MULTIRANCHO:
        return frozenset(getattr(usuario, 'ranchos_ids', None) or ())
    rancho = getattr(usuario, 'rancho_id', None)
    return frozenset() if rancho is None else frozenset({rancho})


def puede_ver_rancho(usuario, rancho_id):
    """True si el usuario tiene acceso al rancho indicado."""
    return rancho_id is not None and rancho_id in ranchos_permitidos(usuario)


def filtrar_por_rancho(consulta, modelo, usuario):
    """Agrega a un select() el filtro por los ranchos permitidos del usuario."""
    permitidos = ranchos_permitidos(usuario)
    if not permitidos:
        return consulta.where(False)
    return consulta.where(modelo.rancho_id.in_(sorted(permitidos)))


def obtener_del_rancho(db, modelo, llave, usuario):
    """Regresa el registro si existe y es de un rancho permitido; si no, 404.

    Se responde 404 (no 403) para no revelar que el registro existe en otro rancho.
    """
    registro = db.get(modelo, llave)
    if registro is None or not puede_ver_rancho(usuario, registro.rancho_id):
        raise HTTPException(status_code=404, detail='No encontrado')
    return registro


def exigir_rancho(usuario, rancho_id):
    """Lanza 404 si el usuario no puede trabajar con ese rancho (altas y cambios)."""
    if not puede_ver_rancho(usuario, rancho_id):
        raise HTTPException(status_code=404, detail='No encontrado')


ENCABEZADOS_SEGURIDAD = {
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'DENY',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
    'Permissions-Policy': 'geolocation=(), microphone=()',
}

HSTS = 'max-age=31536000'


def _es_https(request):
    """True si el usuario llego por HTTPS (directo o detras de CloudFront)."""
    proto = (
        request.headers.get('cloudfront-forwarded-proto')
        or request.headers.get('x-forwarded-proto')
        or request.url.scheme
    )
    return proto.split(',')[0].strip().lower() == 'https'


def agregar_encabezados_seguridad(app):
    """Middleware: agrega encabezados de seguridad a todas las respuestas."""

    @app.middleware('http')
    async def _encabezados(request, call_next):
        respuesta = await call_next(request)
        for nombre, valor in ENCABEZADOS_SEGURIDAD.items():
            respuesta.headers.setdefault(nombre, valor)
        if _es_https(request):
            respuesta.headers.setdefault('Strict-Transport-Security', HSTS)
        return respuesta

    return app

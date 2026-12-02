"""Fotos de partos, ejemplares, campeonatos y correcciones.

En AWS se guardan en un bucket S3 privado (variable S3_BUCKET_FOTOS) y se ven
solo con una URL firmada que caduca. En local, si S3_BUCKET_FOTOS esta vacia,
se guardan en la carpeta backend/media/ y se sirven en /media/.

Uso tipico en un router:

    from app.services import fotos

    clave = await fotos.subir_upload(archivo, rancho_id=rancho.id, categoria='nacimientos')
    nacimiento.foto_clave = clave          # en la BD se guarda la CLAVE, nunca la URL
    ...
    url = fotos.url_foto(nacimiento.foto_clave)   # para mostrarla en la ficha
"""
import re
import uuid
from functools import lru_cache
from pathlib import Path

from app.core.config import config

TAMANO_MAXIMO = 5 * 1024 * 1024  # 5 MB por foto
SEGUNDOS_URL = 3600  # la URL firmada dura 1 hora

CATEGORIAS = ('nacimientos', 'ejemplares', 'campeonatos', 'correcciones')

# Tipo MIME -> extension. HEIC es el formato por defecto de los iPhone.
TIPOS_PERMITIDOS = {
    'image/jpeg': 'jpg',
    'image/png': 'png',
    'image/webp': 'webp',
    'image/heic': 'heic',
}

CARPETA_LOCAL = Path(__file__).resolve().parents[2] / 'media'
PREFIJO_URL_LOCAL = '/media'

# ranchos/<id>/<categoria>/<32 hex>.<ext>: solo claves generadas por subir_foto
_PATRON_CLAVE = re.compile(
    r'^ranchos/[A-Za-z0-9-]{1,64}/(' + '|'.join(CATEGORIAS) + r')/[0-9a-f]{32}\.(jpg|png|webp|heic)$'
)


class FotoInvalida(ValueError):
    """La foto no se acepta (vacia, muy grande, tipo no permitido o categoria mala)."""


def _tipo_real(contenido):
    """Devuelve el tipo MIME segun los primeros bytes del archivo, o None."""
    if contenido.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if contenido.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if contenido[:4] == b'RIFF' and contenido[8:12] == b'WEBP':
        return 'image/webp'
    if contenido[4:8] == b'ftyp' and contenido[8:12] in (b'heic', b'heix', b'mif1', b'msf1'):
        return 'image/heic'
    return None


def validar_foto(contenido):
    """Revisa tamano y tipo de la foto; regresa su extension o lanza FotoInvalida.

    El tipo se toma de los bytes del archivo, no del nombre ni de lo que diga el
    navegador, para que no se pueda subir otra cosa renombrada como .jpg.
    """
    if not contenido:
        raise FotoInvalida('La foto esta vacia.')
    if len(contenido) > TAMANO_MAXIMO:
        raise FotoInvalida('La foto pesa mas de 5 MB.')
    tipo = _tipo_real(contenido)
    if tipo not in TIPOS_PERMITIDOS:
        raise FotoInvalida('Solo se aceptan fotos JPG, PNG, WEBP o HEIC.')
    return TIPOS_PERMITIDOS[tipo]


def _nueva_clave(rancho_id, categoria, extension):
    """Arma la clave unica de la foto dentro del bucket o la carpeta local."""
    if categoria not in CATEGORIAS:
        raise FotoInvalida(f'Categoria de foto no valida: {categoria}')
    rancho = str(rancho_id)
    if not re.fullmatch(r'[A-Za-z0-9-]{1,64}', rancho):
        raise FotoInvalida('rancho_id no valido para una foto.')
    return f'ranchos/{rancho}/{categoria}/{uuid.uuid4().hex}.{extension}'


def clave_valida(clave):
    """True si la clave tiene el formato que genera subir_foto (evita rutas raras)."""
    return bool(clave) and bool(_PATRON_CLAVE.match(clave))


def usa_s3():
    """True si hay bucket configurado (servidor en AWS); False en local."""
    return bool(config.s3_bucket_fotos)


@lru_cache(maxsize=1)
def _cliente_s3():
    """Cliente de S3. En la EC2 toma permisos del rol de la instancia, sin llaves."""
    import boto3

    return boto3.client('s3', region_name=config.aws_region)


def subir_foto(contenido, rancho_id, categoria):
    """Valida y guarda la foto; regresa la clave que se debe guardar en la BD."""
    extension = validar_foto(contenido)
    clave = _nueva_clave(rancho_id, categoria, extension)
    tipo = next(t for t, e in TIPOS_PERMITIDOS.items() if e == extension)
    if usa_s3():
        _cliente_s3().put_object(
            Bucket=config.s3_bucket_fotos,
            Key=clave,
            Body=contenido,
            ContentType=tipo,
        )
    else:
        destino = CARPETA_LOCAL / clave
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(contenido)
    return clave


async def subir_upload(archivo, rancho_id, categoria):
    """Igual que subir_foto, pero recibe el UploadFile de un formulario de FastAPI.

    Lee como maximo 5 MB + 1 byte para no cargar archivos enormes en memoria.
    """
    contenido = await archivo.read(TAMANO_MAXIMO + 1)
    return subir_foto(contenido, rancho_id, categoria)


def url_foto(clave, segundos=SEGUNDOS_URL):
    """URL para ver la foto: firmada y temporal en S3, /media/... en local."""
    if not clave_valida(clave):
        raise FotoInvalida('Clave de foto no valida.')
    if usa_s3():
        return _cliente_s3().generate_presigned_url(
            'get_object',
            Params={'Bucket': config.s3_bucket_fotos, 'Key': clave},
            ExpiresIn=segundos,
        )
    return f'{PREFIJO_URL_LOCAL}/{clave}'

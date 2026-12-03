"""Pruebas del servicio de fotos (local y S3 simulado; no necesitan AWS)."""
import asyncio

import pytest

from app.services import fotos

JPG = b'\xff\xd8\xff\xe0' + b'0' * 100
PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 100


class ClienteS3Falso:
    """Imita los dos metodos de boto3 que usa el servicio."""

    def __init__(self):
        self.subidas = []

    def put_object(self, **kwargs):
        self.subidas.append(kwargs)

    def generate_presigned_url(self, operacion, Params, ExpiresIn):
        return f"https://s3.test/{Params['Bucket']}/{Params['Key']}?expira={ExpiresIn}"


@pytest.fixture
def modo_local(monkeypatch, tmp_path):
    monkeypatch.setattr(fotos.config, 's3_bucket_fotos', '')
    monkeypatch.setattr(fotos, 'CARPETA_LOCAL', tmp_path)
    return tmp_path


@pytest.fixture
def modo_s3(monkeypatch):
    cliente = ClienteS3Falso()
    monkeypatch.setattr(fotos.config, 's3_bucket_fotos', 'bucket-prueba')
    monkeypatch.setattr(fotos, '_cliente_s3', lambda: cliente)
    return cliente


def test_local_guarda_y_regresa_url(modo_local):
    clave = fotos.subir_foto(JPG, rancho_id=7, categoria='nacimientos')
    assert clave.startswith('ranchos/7/nacimientos/') and clave.endswith('.jpg')
    assert (modo_local / clave).read_bytes() == JPG
    assert fotos.url_foto(clave) == f'/media/{clave}'


def test_s3_sube_privado_y_firma_url(modo_s3):
    clave = fotos.subir_foto(PNG, rancho_id='a1b2', categoria='ejemplares')
    subida = modo_s3.subidas[0]
    assert subida['Bucket'] == 'bucket-prueba'
    assert subida['Key'] == clave
    assert subida['ContentType'] == 'image/png'
    assert 'ACL' not in subida  # nunca se hace publica
    url = fotos.url_foto(clave, segundos=600)
    assert url.startswith('https://s3.test/bucket-prueba/') and 'expira=600' in url


def test_rechaza_foto_de_mas_de_5_mb(modo_local):
    grande = b'\xff\xd8\xff' + b'0' * fotos.TAMANO_MAXIMO
    with pytest.raises(fotos.FotoInvalida, match='5 MB'):
        fotos.subir_foto(grande, rancho_id=1, categoria='nacimientos')


def test_rechaza_archivo_que_no_es_imagen(modo_local):
    with pytest.raises(fotos.FotoInvalida):
        fotos.subir_foto(b'%PDF-1.4 no soy foto', rancho_id=1, categoria='nacimientos')


def test_rechaza_vacio_y_categoria_mala(modo_local):
    with pytest.raises(fotos.FotoInvalida):
        fotos.subir_foto(b'', rancho_id=1, categoria='nacimientos')
    with pytest.raises(fotos.FotoInvalida):
        fotos.subir_foto(JPG, rancho_id=1, categoria='otra')


def test_url_rechaza_claves_raras(modo_local):
    for mala in ('../../etc/passwd', 'ranchos/1/nacimientos/../../x.jpg', '', None):
        with pytest.raises(fotos.FotoInvalida):
            fotos.url_foto(mala)


def test_subir_upload_lee_maximo_5_mb(modo_local):
    class Archivo:
        def __init__(self):
            self.leido = None

        async def read(self, n):
            self.leido = n
            return JPG

    archivo = Archivo()
    clave = asyncio.run(fotos.subir_upload(archivo, rancho_id=3, categoria='campeonatos'))
    assert archivo.leido == fotos.TAMANO_MAXIMO + 1
    assert clave.startswith('ranchos/3/campeonatos/')

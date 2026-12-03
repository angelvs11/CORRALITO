# Sincronizacion offline: POST /api/sync (AWS-06)

El celular guarda en cola lo que captura sin internet y, al recuperar la conexion, lo manda en un lote a `POST /api/sync`. El servidor aplica cada operacion **sin duplicar** y responde que paso con cada una.

## Lo que manda el celular

```json
{
  "dispositivo": "cel-ab12",
  "operaciones": [
    {"id": "9b1e0c2e-...-uuid", "tipo": "pesaje.registrar",
     "capturada_en": "2026-12-03T10:15:00-06:00",
     "datos": {"animal_id": "...", "fecha": "2026-12-03", "peso_kg": 31.5}}
  ]
}
```

- `id`: lo genera el celular al capturar (UUID). Es la llave de idempotencia: **el mismo id nunca se aplica dos veces**.
- `rancho_id` (opcional): si viene, debe ser el rancho activo de la sesion.
- El usuario y el rancho salen de la **sesion**, no del lote. Se exige el permiso `capturar`.
- Maximo 200 operaciones por lote.

## Lo que responde (HTTP 200 aunque alguna falle)

```json
{"resumen": {"aplicadas": 1, "duplicadas": 1, "rechazadas": 1, "en_revision": 0},
 "resultados": [
   {"id": "...", "estado": "aplicada"},
   {"id": "...", "estado": "duplicada", "motivo": null},
   {"id": "...", "estado": "rechazada", "motivo": "peso_kg: debe ser mayor a 0."}]}
```

Estados: `aplicada`, `duplicada` (ya estaba; reenviar es seguro), `rechazada` (con motivo) y `en_revision` (reservado para lo que debe revisar la Asociacion). Una rechazada tambien queda guardada: si se reenvia, responde `duplicada` con su motivo, sin reintentar.

## Tipos de operacion disponibles

| Tipo | Que hace | Datos |
|---|---|---|
| `pesaje.registrar` | Agrega un pesaje a un animal del rancho | `animal_id`, `fecha` (AAAA-MM-DD), `peso_kg`, `tipo` (opcional) |
| `baja.registrar` | Reusa `registrar_baja` (mismas reglas que `POST /api/bajas`) | `animal_id`, `tipo`, `fecha`, `motivo_baja_id`, y opcionales `detalle`, `precio`, `comprador` |

## Como agregar un tipo nuevo

1. Escribir una funcion `_aplicar_xxx(db, usuario, rancho, op)` en `app/services/sync_service.py` que llame al servicio del modulo y lance `ErrorOperacion` si no se puede.
2. Agregarla a `MANEJADORES` con el permiso que exige: `'tipo.accion': ('capturar', _aplicar_xxx)`.
3. Escribir su prueba en `tests/test_sync.py`.

## Como se garantiza que no se duplica

La tabla `operaciones_sync` usa el `id` de la operacion como llave primaria. El cambio de datos y la bitacora se guardan en la **misma transaccion**: o quedan los dos o ninguno. Si el mismo id llega en dos peticiones a la vez, la segunda choca con la llave y responde `duplicada`.

## Pendiente (decisiones y dependencias)

- **Nacimientos** (`nacimiento.registrar`): se agrega cuando entre el modulo de partos (PR #25 de Fredy). La regla de 30 dias y lo que va a `en_revision` depende de la respuesta de los asesores.
- **Conflictos ("gana la ultima modificacion")**: hoy pesajes y bajas solo **agregan** registros, asi que no hay conflicto. Para operaciones que **modifican** un dato existente falta la respuesta de los asesores: propuesta = datos comunes por fecha de captura en el celular; nacimientos nunca se sobrescriben y pasan a `en_revision`.
- La fecha del celular se puede alterar: para nacimientos conviene limitar tambien por la fecha en que llego al servidor.

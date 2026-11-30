# infra

Infraestructura en AWS (plan gratuito). Responsables: Angel Valencia e Ioannis Kafkarisios.

## Cuenta AWS (AWS-01)

- Region: **us-east-1 (N. Virginia)**. Todo se crea ahi.
- Plan gratuito de AWS (creditos por 6 meses). Revisar el costo en Billing antes de crear cualquier recurso nuevo.
- La cuenta root tiene MFA y **no se usa** para el dia a dia.
- Grupo IAM `Admins-OviApp` con la politica `AdministratorAccess`.
- Usuarios IAM (acceso a consola, deben cambiar su contrasena al primer inicio):
  - `angel.valencia`
  - `ioannis.kafkarisios`
- La URL de inicio de sesion de la consola la comparte Angel por privado (no se publica aqui porque el repo es publico).
- Alertas de presupuesto (AWS Budgets): 5 USD y 20 USD al mes.

## Base de datos (AWS-02)

| Dato | Valor |
|---|---|
| Servicio | Amazon RDS for PostgreSQL |
| Identificador | `oviapp-db` |
| Clase | `db.t4g.micro` (plantilla de plan gratuito) |
| Almacenamiento | 20 GB gp2, sin autoescalado |
| Despliegue | Single-AZ |
| Base inicial | `oviapp` |
| Usuario maestro | `oviapp_admin` |
| Contrasena | Generada y guardada en **AWS Secrets Manager** (nadie la escribe a mano) |
| Acceso publico | **No** |
| Security group | `oviapp-db-sg` |
| Respaldos | Automaticos, 7 dias |
| Proteccion contra borrado | Activada |

### Como obtener la conexion

1. Consola AWS > RDS > Databases > `oviapp-db` > pestana *Connectivity & security*: ahi esta el **endpoint** y el puerto 5432.
2. Consola AWS > Secrets Manager > el secreto `rds!db-...`: *Retrieve secret value* da usuario y contrasena.
3. Arma la URL: `postgresql+psycopg://USUARIO:CONTRASENA@ENDPOINT:5432/oviapp`.
4. Guardala como secreto `DATABASE_URL` en GitHub > Settings > Secrets and variables > Actions, y en tu `.env` local. **Nunca** en el codigo.

### Por que no es publica

La base no tiene IP publica: solo se conecta desde dentro de la VPC (el backend en EC2/Lambda). Para desarrollo local cada quien usa PostgreSQL en su maquina (ver `.env.example`). Si hace falta conectarse a la de AWS para pruebas, se pide a Angel o Giannis.

## Pendiente

- S3: fotos (nacimientos, ejemplares, campeonatos)
- EC2 o Lambda + API Gateway: backend
- GitHub Actions: despliegue (ver `.github/workflows/`)

Las llaves y contrasenas van en GitHub > Settings > Secrets and variables > Actions, nunca en el codigo.

## Seguridad (AWS-07)

### HTTPS con CloudFront

| Dato | Valor |
|---|---|
| Servicio | Amazon CloudFront, plan **Free** (0 USD/mes) |
| Distribucion | `corralitos-https` (`E1MSLAO0E41S79`) |
| URL publica | **https://d3770z0cke8k7a.cloudfront.net** |
| Origen | EC2 `oviapp-backend`, solo HTTP puerto 80 |
| Visitantes | HTTP se redirige a HTTPS (certificado `*.cloudfront.net`) |
| Cache | `CachingDisabled` (la app es dinamica) + `AllViewer` (pasa cookies, encabezados y query) |
| WAF | Protecciones basicas incluidas en el plan |

El navegador solo habla HTTPS con CloudFront; CloudFront habla con la EC2 dentro de AWS.

Pasos en el servidor (Giannis):

1. En `redeploy.sh` publicar el contenedor en el puerto 80: `-p 80:8000` (hoy es `127.0.0.1:8000:8000`).
2. En `/etc/oviapp.env` agregar `ENTORNO=produccion` y una `SECRET_KEY` de 32 caracteres o mas
   (`python -c "import secrets; print(secrets.token_urlsafe(48))"`). Con `ENTORNO=produccion` la app no arranca si la llave es corta.
3. Ya que responda en el 80: en el security group `oviapp-backend-sg` cambiar la regla HTTP 80 de `0.0.0.0/0`
   a la prefix list administrada `com.amazonaws.global.cloudfront.origin-facing`. Asi nadie entra a la EC2 saltandose HTTPS.
4. Si la EC2 se detiene, su DNS publico cambia y hay que actualizar el origen de CloudFront (o asignarle una Elastic IP).

### Aislamiento por rancho

- `backend/app/core/seguridad.py` tiene los helpers que **todo router** debe usar:
  `filtrar_por_rancho`, `obtener_del_rancho` (404 si es de otro rancho) y `exigir_rancho` (al crear).
- `backend/tests/test_seguridad.py` prueba que un productor del rancho A no ve ni edita un animal del rancho B,
  y revisa que toda tabla nueva tenga `rancho_id` o este en la lista `TABLAS_SIN_RANCHO`.
- La app agrega encabezados de seguridad a todas las respuestas (HSTS solo cuando la peticion llego por HTTPS).

### Secretos

- Revision del historial de Git (39 commits, todas las ramas) al 30-nov-2026: sin llaves de AWS, contrasenas reales,
  `.env` ni archivos `.pem`. Solo aparece la URL de la base local de Docker (`oviapp_local`), que no es secreta.
- El CI corre **gitleaks** en cada push y PR (job `Secretos (gitleaks)`); si encuentra una llave, falla.
- Si alguna vez se sube una llave por error: se **revoca** en AWS de inmediato (borrarla del repo no basta).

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

## Fotos en S3 (AWS-04)

| Dato | Valor |
|---|---|
| Bucket | `corralitos-fotos-uag` (us-east-1) |
| Acceso publico | Bloqueado por completo; las fotos se ven solo con URL firmada de 1 hora |
| Cifrado | SSE-S3 (por defecto) |
| Claves | `ranchos/<rancho_id>/<categoria>/<uuid>.<ext>` |
| Permisos | Politica `CORRALITOS-S3-Fotos` (PutObject, GetObject, DeleteObject solo en `ranchos/*`) adjunta al rol `oviapp-ec2-ssm-role` de la EC2 |

El backend no usa llaves de AWS: boto3 toma los permisos del rol de la EC2. Para activarlo en el servidor agrega a `/etc/oviapp.env`:

```
S3_BUCKET_FOTOS=corralitos-fotos-uag
AWS_REGION=us-east-1
```

y vuelve a desplegar. En local deja `S3_BUCKET_FOTOS` vacio: las fotos se guardan en `backend/media/`.

## Pendiente

- EC2 o Lambda + API Gateway: backend
- GitHub Actions: despliegue (ver `.github/workflows/`)

Las llaves y contrasenas van en GitHub > Settings > Secrets and variables > Actions, nunca en el codigo.

## Backend en EC2 (AWS-03)

| Dato | Valor |
|---|---|
| Servicio | Amazon EC2 |
| Nombre | `oviapp-backend` |
| Sistema | Ubuntu Server |
| Tipo | `t3.micro` (elegible para el plan gratuito) |
| Region / red | us-east-1, misma VPC que `oviapp-db` |
| Security group | `oviapp-backend-sg` |
| Rol de la instancia | `oviapp-ec2-ssm-role` (SSM y acceso al bucket de fotos) |
| Software | Docker, Nginx y Git |

La URL publica se comparte por privado (no se publica aqui).

### Como funciona

```
Internet -> Nginx (puerto 80) -> contenedor Docker oviapp-backend (127.0.0.1:8000) -> RDS (puerto 5432)
```

- `oviapp-backend-sg`: SSH (22) solo desde la IP de quien administra, HTTP (80) abierto.
- `oviapp-db-sg`: permite PostgreSQL (5432) desde `oviapp-backend-sg`.
- El contenedor solo escucha en `127.0.0.1:8000`; Nginx (`/etc/nginx/sites-available/oviapp`) hace de proxy.
- Variables de entorno: archivo `/etc/oviapp.env` en el servidor (permisos 600), nunca en el repo. Contiene `DATABASE_URL` (con la contrasena codificada con `urllib.parse.quote`), `SECRET_KEY`, `ENTORNO` y `S3_BUCKET_FOTOS`.
- Entrar al servidor: `ssh -i <llave.pem> ubuntu@<IP-publica>`, o desde la consola (EC2 > Connect > Session Manager, luego `sudo -iu ubuntu`). La llave `.pem` se guarda fuera del repo y de OneDrive.

### Desplegar desde cero

1. Crear la instancia en la misma VPC que RDS, con `oviapp-backend-sg` y el rol `oviapp-ec2-ssm-role`.
2. Instalar: `sudo apt update && sudo apt install -y docker.io nginx git`, luego `sudo systemctl enable --now docker` y `sudo usermod -aG docker ubuntu`.
3. `git clone -b develop https://github.com/angelvs11/CORRALITO.git ~/CORRALITO`
4. Crear `/etc/oviapp.env` con las variables de arriba (formato en `.env.example`).
5. Configurar Nginx como proxy a `127.0.0.1:8000` y recargarlo.
6. Correr `bash /home/ubuntu/CORRALITO/infra/redeploy.sh`.

### Redesplegar a mano

Entrar al servidor y correr `bash /home/ubuntu/CORRALITO/infra/redeploy.sh`. Debe terminar mostrando `{"estado":"ok","base_de_datos":"ok"}`.

### Revisar que funciona

- `docker ps` (estado `Up`) y `docker logs --tail 40 oviapp-backend`.
- `curl http://<IP-publica>/api/salud`

### Limitaciones conocidas

- La IP publica cambia si la instancia se **detiene** y se vuelve a iniciar (reiniciar no la cambia).
- La contrasena de RDS la administra Secrets Manager y puede rotarse sola; si se rota, hay que actualizar `/etc/oviapp.env` y volver a correr `redeploy.sh`.

## Despliegue automatico (AWS-05)

Archivo: `.github/workflows/deploy.yml`.

```
merge a develop -> pytest -> (si pasa) -> credenciales temporales (OIDC) -> AWS Systems Manager -> EC2 corre redeploy.sh
```

- **Cuando corre:** con cada push a `develop`, o a mano desde la pestana Actions (Run workflow).
- **Si las pruebas fallan, no se despliega** (el job `deploy` depende de `test`).
- **Sin llaves guardadas ni puerto 22 abierto:** GitHub pide credenciales temporales al rol `oviapp-github-deploy` por OIDC. Ese rol solo se puede usar desde la rama `develop` de este repo y solo puede mandar comandos a la instancia `oviapp-backend`.
- **Secretos del repo (no son contrasenas):** `AWS_ROLE_ARN` (ARN del rol) y `EC2_INSTANCE_ID` (ID de la instancia).
- **Un solo servidor:** hace de ambiente de pruebas (dev). Cuando exista uno de produccion se agrega la rama `main` con su propio job.

### Que hay que tener en AWS

1. Rol `oviapp-ec2-ssm-role` con la politica `AmazonSSMManagedInstanceCore`, asignado a la instancia (aparece Online en Systems Manager > Fleet Manager).
2. Proveedor OIDC `token.actions.githubusercontent.com` (audiencia `sts.amazonaws.com`) en IAM.
3. Rol `oviapp-github-deploy` con confianza en `repo:angelvs11/CORRALITO:ref:refs/heads/develop` y una politica que permite `ssm:SendCommand` (documento `AWS-RunShellScript` y esa instancia) y `ssm:GetCommandInvocation`.

### Si el despliegue falla

Abrir la ejecucion en la pestana Actions y leer el log del job `deploy` (muestra lo que respondio el servidor). Se puede redesplegar a mano con el script de arriba.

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

1. ~~Publicar la app en el puerto 80~~: hecho, Nginx en la EC2 recibe el puerto 80 y pasa a `127.0.0.1:8000` (ver *Backend en EC2*).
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

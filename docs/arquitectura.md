# Arquitectura en la nube y costos (AWS-08)

Documento de la infraestructura de OviApp en AWS: que servicios usamos, como se conectan, como se despliega y cuanto cuesta. La guia operativa paso a paso esta en `infra/README.md`.

## 1. Resumen

OviApp (backend en Python con FastAPI) corre en **un servidor EC2** dentro de un contenedor Docker, con **Nginx** al frente. Guarda sus datos en **PostgreSQL (Amazon RDS)**, que no es publico, y las fotos de nacimientos en **Amazon S3**. Todo esta en la region **us-east-1 (N. Virginia)**, con una cuenta del plan gratuito de AWS.

## 2. Diagrama

```mermaid
flowchart LR
  U["Celular / navegador"] -->|HTTPS| CF["CloudFront (en configuracion)"]
  CF -->|HTTP 80| EC2

  subgraph AWS["AWS us-east-1"]
    subgraph VPC["VPC (red privada)"]
      EC2["EC2 oviapp-backend<br/>Nginx + contenedor Docker (FastAPI)"]
      RDS[("RDS PostgreSQL oviapp-db<br/>sin acceso publico")]
    end
    S3[("S3 corralitos-fotos-uag<br/>fotos de nacimientos")]
    SM["Secrets Manager<br/>contrasena de RDS"]
  end

  EC2 -->|puerto 5432| RDS
  EC2 -->|fotos| S3
  SM -.->|contrasena| EC2
  GH["GitHub Actions<br/>(merge a develop)"] -->|OIDC + SSM| EC2
```

Flujo: la persona abre OviApp en el celular o el navegador; la peticion llega a Nginx (puerto 80), que la pasa al contenedor (puerto 8000 interno); el backend consulta PostgreSQL y sube o lee fotos en S3.

## 3. Servicios usados

| Servicio | Recurso | Para que sirve |
|---|---|---|
| Amazon EC2 | `oviapp-backend`, tipo `t3.micro`, Ubuntu Server | Corre Nginx y el contenedor del backend |
| Amazon RDS | `oviapp-db`, PostgreSQL, `db.t4g.micro`, 20 GB, respaldos de 7 dias | Base de datos relacional |
| Amazon S3 | `corralitos-fotos-uag` | Fotos de nacimientos |
| AWS Secrets Manager | secreto de la contrasena de RDS | Guarda la contrasena administrada por RDS |
| AWS IAM | `oviapp-ec2-ssm-role`, `oviapp-github-deploy`, usuarios del equipo | Permisos minimos para el servidor y para el despliegue |
| AWS Systems Manager (SSM) | Run Command sobre `oviapp-backend` | Ejecuta el redespliegue sin abrir el puerto SSH al mundo |
| Amazon CloudFront | `d3770z0cke8k7a.cloudfront.net` | HTTPS delante del servidor |
| AWS Budgets | alertas de 5 y 20 USD | Aviso por correo si el gasto sube |

## 4. Red y seguridad

- **Una VPC** compartida por la base de datos y el servidor.
- **`oviapp-db-sg`:** acepta PostgreSQL (5432) solo desde `oviapp-backend-sg` (y una IP de administracion). La base **no tiene acceso publico**.
- **`oviapp-backend-sg`:** SSH (22) solo desde la IP de quien administra; HTTP (80) abierto. Cuando CloudFront funcione, el puerto 80 se restringe a CloudFront (lista de prefijos `com.amazonaws.global.cloudfront.origin-facing`).
- **Contrasenas y llaves:** ninguna esta en el repo. La contrasena de RDS vive en Secrets Manager; las variables del servidor, en `/etc/oviapp.env` (permisos 600).
- **Despliegue sin llaves:** GitHub obtiene credenciales temporales por OIDC. El rol `oviapp-github-deploy` solo funciona desde la rama `develop` de este repo y solo puede mandar comandos a la instancia del backend.
- **Servidor:** el rol `oviapp-ec2-ssm-role` permite SSM y acceso de lectura/escritura solo al bucket de fotos.

## 5. Variables de entorno del servidor

Archivo `/etc/oviapp.env`, **nunca en el repo** (el formato esta en `.env.example`):

| Variable | Contenido |
|---|---|
| `DATABASE_URL` | URL de conexion a RDS (`postgresql+psycopg://usuario:contrasena@endpoint:5432/oviapp`); la contrasena va codificada con `urllib.parse.quote` |
| `SECRET_KEY` | Clave aleatoria de la app (con `ENTORNO=produccion` debe tener al menos 32 caracteres; se genera con `openssl rand -hex 32`) |
| `ENTORNO` | `produccion` en el servidor |
| `S3_BUCKET_FOTOS` | `corralitos-fotos-uag` |

Secretos del repo en GitHub (los crea quien administra el repo): `AWS_ROLE_ARN` y `EC2_INSTANCE_ID`.

## 6. Como desplegar

**Redesplegar (lo normal):** al hacer merge a `develop`, el workflow `.github/workflows/deploy.yml` corre las pruebas y, solo si pasan, actualiza el servidor. Tambien se puede lanzar a mano desde la pestana Actions, o entrando al servidor y corriendo:

```bash
bash /home/ubuntu/CORRALITO/infra/redeploy.sh
```

El script hace `git pull` de `develop`, reconstruye la imagen, recrea el contenedor y comprueba `/api/salud`. Debe terminar con `{"estado":"ok","base_de_datos":"ok"}`.

**Desde cero (resumen):**
1. Crear la instancia EC2 (Ubuntu) en la misma VPC que RDS, con `oviapp-backend-sg` y el rol `oviapp-ec2-ssm-role`.
2. Instalar Docker, Nginx y Git; clonar el repo en `/home/ubuntu/CORRALITO`.
3. Crear `/etc/oviapp.env` con las variables de la seccion 5.
4. Configurar Nginx como proxy a `127.0.0.1:8000`.
5. Correr `redeploy.sh`.

El detalle de cada paso esta en `infra/README.md`.

## 6.1 Como comprobar que funciona

- `docker ps` debe mostrar `oviapp-backend` en estado `Up`.
- `curl http://<IP-publica>/api/salud` debe responder `{"estado":"ok","base_de_datos":"ok"}`.
- Logs: `docker logs --tail 40 oviapp-backend`.

## 7. Costos mensuales estimados

Precios de lista de us-east-1; **verificar en AWS Pricing Calculator y en Billing > Cost Explorer** antes de entregar.

| Servicio | Detalle | Costo mensual estimado (USD) |
|---|---|---|
| EC2 | t3.micro, encendida todo el mes | 7.60 |
| IP publica del servidor | cargo por hora de IPv4 publica | 3.65 |
| RDS | db.t4g.micro + 20 GB | 14.00 |
| Secrets Manager | 1 secreto | 0.40 |
| S3 y CloudFront | volumen del prototipo (muy bajo) | menos de 1.00 |
| **Total aproximado** | | **26** |

## 8. Credito del plan gratuito

| Dato | Valor |
|---|---|
| Credito previsto | hasta 200 USD durante 6 meses (segun AWS-01) |
| Credito activo hoy | 0.00 USD (Billing > Credits, 2 de diciembre de 2026: 0 creditos activos) |
| **Fecha en que se acaba el credito** | **No aplica: la cuenta no tiene creditos activos a la fecha** |
| Alertas | Budgets en 5 y 20 USD, por correo a Angel |

Como no hay creditos activos, el costo mensual estimado (seccion 7) se carga a la tarjeta del titular de la cuenta. Hay que decidir con el equipo si la infraestructura sigue encendida despues de la demo o si se apaga para evitar el cargo.

## 9. Riesgos y limitaciones conocidas

- **Contrasena de RDS rotativa:** esta administrada por Secrets Manager y puede rotarse sola. Si cambia, hay que actualizar `/etc/oviapp.env` y volver a correr `redeploy.sh`. Pendiente: decidir con el equipo si se desactiva la rotacion o se crea un usuario propio de la app.
- **IP publica cambiante:** si la instancia se detiene y se vuelve a iniciar, cambia la IP publica (reiniciar no la cambia).
- **Un solo servidor:** hace de ambiente de pruebas y de produccion; no hay alta disponibilidad.
- **HTTPS:** CloudFront (`dxxxx.cloudfront.net`) da HTTPS delante del servidor, y el puerto 80 del security group se restringe a CloudFront. Sin CloudFront, el servidor solo responde por HTTP.
- **Ambientes:** si mas adelante hay un servidor de produccion separado, se agrega la rama `main` con su propio job en `deploy.yml`.

# PaperControl Móvil API

Backend FastAPI para PaperControl Móvil. Concentra las reglas de negocio; los clientes Flutter/React consumen esta API.

## Stack

- Python 3.13 + FastAPI
- SQLAlchemy 2.0 + Alembic
- PostgreSQL 16 local (también funciona SQLite para pruebas rápidas y Docker para despliegue)
- Auth: JWT + bcrypt con roles `administrador`, `vendedor` y `cliente`

## Estructura

```
Backend/
├── app/
│   ├── main.py                 # FastAPI, CORS, /health, router /api/v1
│   ├── core/
│   │   ├── config.py           # pydantic-settings, lee .env
│   │   └── database.py         # engine, SessionLocal, Base, get_db
│   ├── api/
│   │   ├── router.py           # APIRouter(prefix="/api/v1")
│   │   ├── deps.py             # get_current_user y require_roles
│   │   └── routes/
│   │       ├── auth.py         # registro, login y /auth/me
│   │       ├── health.py
│   │       ├── inventario.py   # existencias, resumen y alertas
│   │       ├── pedidos.py      # pedidos, estados, pagos y recordatorios
│   │       ├── productos.py    # catálogo CRUD, ajustes y kardex
│   │       ├── reportes.py     # ventas, rotación y cuentas por cobrar
│   │       └── usuarios.py     # cuentas, roles y token push
│   ├── models/                 # 6 tablas SQLAlchemy
│   ├── schemas/                # Pydantic schemas
│   └── services/               # auth, notificaciones push y recordatorios
├── alembic/                    # Migraciones
├── tests/
├── requirements.txt
├── .env.example
├── Dockerfile
└── docker-compose.yml
```

## Modelo de datos (Día 1)

- `usuario`: id, nombre, email, password_hash, rol, telefono, fcm_token, activo, created_at
- `producto`: id, codigo, nombre, descripcion, categoria, precio, stock, stock_minimo, proveedor, foto_url, activo, created_at
- `pedido`: id, cliente_id, vendedor_id, estado, total, fecha_vencimiento, recordatorio_enviado_at, created_at, updated_at
- `detalle_pedido`: id, pedido_id, producto_id, cantidad, precio_unitario, subtotal
- `pago`: id, pedido_id, usuario_id, monto, metodo, referencia, created_at
- `movimiento_inventario`: id, producto_id, usuario_id, tipo, cantidad, stock_anterior, stock_nuevo, motivo, created_at

## Configuración local (Windows / PowerShell)

```powershell
cd Backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env  # si no existe .env
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Verificar:
- `GET http://127.0.0.1:8000/health` → `{"status":"ok","service":"papercontrol-backend","database":"ok"}`
- Docs: `http://127.0.0.1:8000/docs`

## Endpoints principales

| Método | Ruta | Acceso | Propósito |
| --- | --- | --- | --- |
| POST | `/api/v1/auth/register` | público | Registro de cliente (RF-01) |
| POST | `/api/v1/auth/login` | público | Inicia sesión y devuelve token + usuario |
| GET | `/api/v1/auth/me` | autenticado | Perfil de la sesión actual |
| POST | `/api/v1/auth/me/eliminar` | autenticado | Elimina la propia cuenta (anonimiza sus datos) |
| GET | `/privacidad` | público | Política de privacidad publicada |
| GET | `/eliminar-cuenta` | público | Instrucciones de eliminación de cuenta |
| GET | `/api/v1/productos` | autenticado | Catálogo con `q` y `categoria` |
| GET | `/api/v1/productos/{id}` | autenticado | Ficha del producto |
| GET | `/api/v1/productos/codigo/{codigo}` | autenticado | Busca un producto activo por código de barras (RF-08) |
| POST/PUT/DELETE | `/api/v1/productos…` | administrador | Alta, edición y baja lógica |
| POST | `/api/v1/productos/{id}/ajustes` | admin/vendedor | Entrada, salida o ajuste de stock |
| GET | `/api/v1/productos/{id}/movimientos` | admin/vendedor | Kardex del producto |
| GET | `/api/v1/inventario` | admin/vendedor | Existencias y valor por producto |
| GET | `/api/v1/inventario/resumen` | admin/vendedor | Totales y productos en stock mínimo |
| GET | `/api/v1/inventario/alertas` | admin/vendedor | Productos en stock mínimo |
| GET | `/api/v1/pedidos/mios` | autenticado | Historial propio (CA-17) |
| GET | `/api/v1/pedidos` | admin/vendedor | Todos los pedidos |
| POST | `/api/v1/pedidos` | autenticado | Crea un pedido pendiente (RF-11) |
| POST | `/api/v1/pedidos/{id}/confirmar` | admin/vendedor | Confirma y descuenta stock |
| POST | `/api/v1/pedidos/{id}/estado` | admin/vendedor | Cambia el estado del pedido |
| PATCH | `/api/v1/pedidos/{id}/vencimiento` | admin/vendedor | Fecha de pago acordada (RF-20) |
| POST | `/api/v1/pedidos/{id}/pagos` | admin/vendedor | Pago total o abono |
| POST | `/api/v1/pedidos/recordatorios` | administrador | Envía recordatorios vencidos |
| GET | `/api/v1/reportes/ventas` | administrador | Ventas por día, semana y mes |
| GET | `/api/v1/reportes/productos` | administrador | Rotación de productos |
| GET | `/api/v1/reportes/cuentas-por-cobrar` | administrador | Cartera pendiente |
| GET | `/api/v1/pagos/{pago_id}/comprobante` | admin/vendedor o cliente dueño | Comprobante PDF del pago (RF-17) |
| GET | `/api/v1/usuarios` | admin/vendedor | Cuentas (el vendedor solo ve clientes) |
| POST/PATCH | `/api/v1/usuarios…` | administrador | Creación y gestión de roles |
| PUT/DELETE | `/api/v1/usuarios/me/fcm-token` | autenticado | Alta/baja del token push |

El stock nunca queda negativo: una salida mayor a la existencia se rechaza con
`400`; todo cambio genera un movimiento de kardex con usuario, fecha y motivo.

## Privacidad y eliminación de cuenta (Google Play)

El backend publica dos páginas HTML públicas para la ficha de la tienda:

- `GET /privacidad`: política de privacidad con el responsable del tratamiento.
- `GET /eliminar-cuenta`: pasos para eliminar la cuenta desde la app o por correo.

Los datos del responsable se configuran por variables de entorno:

```env
NEGOCIO_NOMBRE=PaperControl
NEGOCIO_NIT=
PRIVACIDAD_EMAIL=privacidad@papercontrol.com
PRIVACIDAD_TELEFONO=
PRIVACIDAD_DIRECCION=
```

La eliminación desde la app usa `POST /api/v1/auth/me/eliminar` con la
contraseña actual. La cuenta se desactiva, se anonimizan nombre, correo,
teléfono y token push, se cancelan los pedidos pendientes y se conservan los
pedidos/pagos completados como registros contables sin datos personales. No se
permite eliminar la única cuenta de administrador activa.

## Notificaciones push (RF-19/RF-20/RF-21)

El backend envía notificaciones por Firebase Cloud Messaging cuando se confirma
o cambia el estado de un pedido, cuando se registra un pago y cuando un producto
toca su stock mínimo. Si no hay credenciales, usa un notificador no-op que deja
constancia en el log y nunca rompe la operación.

Variables de entorno para activarlo:

```env
FCM_ENABLED=true
FIREBASE_CREDENTIALS_FILE=C:\ruta\segura\firebase-service-account.json
```

- La cuenta de servicio es secreta: guárdala fuera del repositorio.
- `POST /pedidos/recordatorios` procesa los saldos vencidos; puede invocarse
  desde un cron o desde el panel. Cada pedido recibe el recordatorio una sola vez.
- Sin proyecto Firebase no se pueden verificar los envíos reales.

El stock nunca queda negativo: una salida mayor a la existencia se rechaza con
`400`; todo cambio genera un movimiento de kardex con usuario, fecha y motivo.

## Datos de demostración

```powershell
.\.venv\Scripts\python.exe -m app.db.seed
```

| Rol | Correo | Contraseña |
| --- | --- | --- |
| Administrador | `admin@papercontrol.com` | `Admin123!` |
| Vendedor | `vendedor@papercontrol.com` | `Vendedor123!` |
| Cliente | `cliente@papercontrol.com` | `Cliente123!` |

> Cambiar estas credenciales y `JWT_SECRET` antes de publicar.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Cobertura actual (51 pruebas): autenticación y registro, permisos por rol,
gestión de cuentas, catálogo con búsqueda/filtros, alta con validación, baja
lógica, ajustes de stock, kardex, alertas de stock mínimo, pedidos y
transiciones, pagos/abonos, comprobante PDF, notificaciones (con notificador de
prueba), recordatorios de saldo, reportes y cierre de caja.

El comprobante se genera en el servidor con `fpdf2`; la app solo descarga los
bytes y los comparte, de modo que el diseño sea el mismo en móvil y web.

## Docker / PostgreSQL (preparado)

Docker no es requerido para el Día 1 local. Cuando esté disponible:

```powershell
docker compose up --build
```

El servicio `api` usa `DATABASE_URL=postgresql+psycopg://papercontrol:papercontrol@db:5432/papercontrol`.
Para local con Postgres, ajusta `DATABASE_URL` en `.env` usando el valor comentado en `.env.example`.

## Notas

- `.env` no se versiona; usar `.env.example` como plantilla.
- `CORS_ORIGINS` se configura por entorno (JSON list).
- `JWT_SECRET` debe cambiarse en producción.

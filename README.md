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
│   │       ├── auth.py         # login y /auth/me
│   │       ├── health.py
│   │       ├── inventario.py   # existencias, resumen y alertas
│   │       ├── pedidos.py      # historial propio y listado del personal
│   │       ├── productos.py    # catálogo CRUD, ajustes y kardex
│   │       └── usuarios.py     # listado solo administrador
│   ├── models/                 # 6 tablas SQLAlchemy
│   ├── schemas/                # Pydantic schemas
│   └── services/               # Lógica de negocio (próximas fases)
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
- `pedido`: id, cliente_id, vendedor_id, estado, total, created_at, updated_at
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

## Endpoints principales (Día 2)

| Método | Ruta | Acceso | Propósito |
| --- | --- | --- | --- |
| POST | `/api/v1/auth/login` | público | Inicia sesión y devuelve token + usuario |
| GET | `/api/v1/auth/me` | autenticado | Perfil de la sesión actual |
| GET | `/api/v1/productos` | autenticado | Catálogo con `q` y `categoria` |
| GET | `/api/v1/productos/{id}` | autenticado | Ficha del producto |
| POST/PUT/DELETE | `/api/v1/productos…` | administrador | Alta, edición y baja lógica |
| POST | `/api/v1/productos/{id}/ajustes` | admin/vendedor | Entrada, salida o ajuste de stock |
| GET | `/api/v1/productos/{id}/movimientos` | admin/vendedor | Kardex del producto |
| GET | `/api/v1/inventario` | admin/vendedor | Existencias y valor por producto |
| GET | `/api/v1/inventario/resumen` | admin/vendedor | Totales y productos en stock mínimo |
| GET | `/api/v1/inventario/alertas` | admin/vendedor | Productos en stock mínimo |
| GET | `/api/v1/pedidos/mios` | autenticado | Historial propio (CA-17) |
| GET | `/api/v1/pedidos` | admin/vendedor | Todos los pedidos |
| GET | `/api/v1/usuarios` | administrador | Cuentas registradas |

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

Cobertura del Día 2: autenticación, permisos por rol, historial propio,
catálogo con búsqueda/filtros, alta con validación, baja lógica, ajustes de
stock, kardex y alertas de stock mínimo (20 pruebas).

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

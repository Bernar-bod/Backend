# PaperControl Móvil API

Backend FastAPI para PaperControl Móvil. Concentra las reglas de negocio; los clientes Flutter/React consumen esta API.

## Stack

- Python 3.13 + FastAPI
- SQLAlchemy 2.0 + Alembic
- Base de datos: SQLite por defecto (local), PostgreSQL listo vía Docker
- Auth planeada: JWT + bcrypt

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
│   │   └── routes/
│   │       └── health.py
│   ├── models/                 # 6 tablas SQLAlchemy
│   ├── schemas/                # Pydantic schemas (Día 2+)
│   └── services/               # Lógica de negocio (Día 2+)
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

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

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

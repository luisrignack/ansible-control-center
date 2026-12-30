# Deprecaciones y compatibilidad

La aplicación conserva algunas rutas y tablas heredadas para no romper
marcadores, enlaces guardados o integraciones existentes. Ninguna se usa ya
desde la interfaz actual.

## Rutas heredadas (solo redirección)

Estas rutas responden con `301`/`302` y añaden las cabeceras `Deprecation:
true` y `X-ACC-Deprecated`. Se retirarán en la próxima versión mayor.

| Ruta heredada | Destino actual |
|---|---|
| `/history` | `/ejecuciones?tab=historial` |
| `/modulos` | `/tareas?tab=ocultas` |
| `/mis-solicitudes` | `/solicitudes?tab=mias` |
| `/audit` | `/sistema?tab=auditoria` |
| `/metricas` | `/sistema?tab=rendimiento` |
| `/configuracion` | `/sistema?tab=ajustes` |
| `/acerca-de` | `/sistema?tab=acerca-de` |
| `/preview/<batch_id>` | `/batches/<batch_id>` |
| `GET /passwords` | `/credenciales` |

`POST /passwords` se mantiene por compatibilidad con clientes antiguos, pero
la interfaz usa `/credenciales`.

## Rutas activas con nombre histórico

No son alias: la interfaz las sigue usando internamente.

- `/modulos/<task_id>/ocultar`, `/modulos/<task_id>/mostrar` y
  `/modulos/restaurar` gestionan las tarjetas ocultas del catálogo.
- `/aprobaciones` es el `POST` que aprueba o rechaza solicitudes desde
  `/solicitudes?tab=aprobaciones`.

## Modelos y tablas heredadas

Las tablas `executions` y `execution_summaries`, junto con
`models/execution.py` (marcado como deprecado en su cabecera y en
`models/db.py`), se conservan por compatibilidad de lectura y para no romper
instalaciones que migran desde esquemas antiguos. El historial principal es
`execution_batches` + `execution_hosts`. No se escribirán nuevas funciones
sobre las tablas heredadas y su eliminación se planificará tras un periodo de
migración asistida.

## Prototipos

Los prototipos de login, cintillo y propuestas de interfaz que vivían en
`static/prototipos/` y `docs/propuestas-*` se retiraron para reducir peso de
la imagen y evitar servir contenido de diseño sin autenticación. El estilo
elegido para el acceso se integró en `templates/auth/` y
`static/css/login.css`.

## Compatibilidad comprobada

Las respuestas de las rutas heredadas GET/HEAD incluyen `Deprecation: true` y
`X-ACC-Deprecated`; las pruebas de regresión están en
`tests/test_mejoras_operacion_2026_12_29.py`. El mapa de rutas se mantiene
explícito en `tests/test_estructura_app.py` para revisar cada alta o retirada.

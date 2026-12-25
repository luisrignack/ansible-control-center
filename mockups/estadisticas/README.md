# Maqueta local · Estadísticas y Mis ejecuciones

Maqueta estática para revisar el aspecto de la propuesta **antes** de tocar la
aplicación. No está conectada a Flask, no usa la base de datos y no ejecuta
ninguna acción real. Reutiliza `static/css/app.css`, Bootstrap e iconos ya
empaquetados en el proyecto.

## Páginas

- `index.html` — vista **Estadísticas**, visible solo para administradores.
  Incluye resumen global, resultado por estación, motivos registrados, filtros
  y reporte histórico por estación con grupo, usuario que ejecutó (`operator`),
  usuario del sistema (`admin_user`), IP, SO/versión, estado, motivo y duración.
- `operador.html` — vista **Mis ejecuciones** para operadores. No muestra la
  sección Estadísticas en la navegación; solo enseña el progreso en curso y los
  lotes propios del operador.

## Cómo verla

Desde la raíz del proyecto:

```bash
python3 -m http.server 8765 --directory .
```

Abrir `http://localhost:8765/mockups/estadisticas/`.

También se puede abrir directamente `mockups/estadisticas/index.html` en el
navegador; las rutas a `static/` son relativas.

## Criterios reflejados en la maqueta

- **Correcto en verde** tanto si la estación ya cumplía (sin cambios) como si
  el playbook modificó su configuración. La diferencia queda como detalle de
  auditoría (`Ya cumplía; sin cambios` / `Modificado en esta ejecución`).
- **Solo el administrador** ve `Estadísticas`, los indicadores globales y la
  exportación. Los operadores solo ven sus propios progresos y lotes.
- **Usuario que ejecutó** (`luis.rignack`, `ana.perez`, …) y **usuario del
  sistema** usado por Ansible (`root (SSH)`, `Administrator (WinRM)`) se
  muestran como columnas separadas.
- **Motivos estructurados** legibles junto al mensaje técnico (por ejemplo
  `unreachable_no_response`, `icmp_ok_ssh_refused`, `verification_failed`),
  distinguiendo “sin respuesta” de un fallo de autenticación o del playbook.
- **SO y versión** por estación, por ejemplo `Ubuntu 22.04.1 LTS` o
  `Windows 10 Pro 22H2 (19045)`.
- **Grupo** como instantánea histórica del nombre en el momento de ejecutar.

Los datos mostrados son ficticios y sirven únicamente para valorar el diseño.

# Propuestas de login — `static/prototipos/login`

15 vistas modernas de inicio de sesión para **Plataforma de automatización de tareas**,
autocontenidas y alineadas con los tokens reales de `static/css/app.css`:

- Tema oscuro: `#060d1a` / `#030812`, superficies `#0c1729`–`#16294a`,
  acento `#4d8dff`, fuerte `#2563eb` y teal `#38bdf8`.
- Tema claro: `#f4f7fb` / `#e9f0f8`, superficies blancas, acento `#0066cc`,
  fuerte `#0052a3` y teal `#0099cc`.
- Logotipo local `static/img/logo-azul.png` / `logo-negro.png` (vía `../../img/`).
- Sin CDN, fuentes externas ni peticiones de red.

| # | Archivo | Tema | Idea |
|---|---|---|---|
| 01 | `01-orbit-rings.html` | Oscuro | Anillos concéntricos animados y tarjeta de cristal |
| 02 | `02-split-mesh.html` | Claro | Panel institucional azul con retícula y acceso limpio |
| 03 | `03-neon-grid.html` | Oscuro | Horizonte en perspectiva y marco luminoso cian/azul |
| 04 | `04-floating-labels.html` | Claro | Etiquetas flotantes y tarjeta translúcida con halos |
| 05 | `05-vertical-rail.html` | Oscuro | Riel lateral de marca y contexto operativo |
| 06 | `06-bento-login.html` | Claro | Rejilla bento con métricas y tarjeta de acceso |
| 07 | `07-console-boot.html` | Oscuro | Consola de arranque y formulario de autenticación |
| 08 | `08-wave-gradient.html` | Oscuro | Ondas SVG azul/cian y tarjeta centrada |
| 09 | `09-glass-navy.html` | Oscuro | Cristal esmerilado sobre formas azul marino |
| 10 | `10-minimal-topbar.html` | Claro | Barra superior fija y titular grande |
| 11 | `11-clock-ops.html` | Oscuro | Reloj UTC en vivo, zonas horarias y acceso lateral |
| 12 | `12-cards-stack.html` | Claro | Tarjetas apiladas con rotación leve |
| 13 | `13-ring-focus.html` | Oscuro | Anillos de foco y formulario limpio |
| 14 | `14-soft-pill.html` | Claro | Campos y botón tipo píldora con borde degradado |
| 15 | `15-hero-glass.html` | Oscuro | Hero operativo con métricas y panel glass |

Abre `index.html` para ver la galería con previsualizaciones. Todas usan
`method="post"` y los campos `username`, `password` y `remember`, e incluyen
botón de mostrar/ocultar contraseña con `aria-label` y `aria-pressed`.

Para integrar una vista en `templates/auth/login.html`, añade el token CSRF
(`{{ csrf_token() }}`) y el campo oculto `next`, y adapta la ruta del logotipo
a `url_for('static', filename='img/...')`.

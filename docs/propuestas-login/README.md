# Propuestas de login — Ansible Control Center

Diez vistas de inicio de sesión para la consola **Ansible Control Center**, todas
alineadas con la identidad del proyecto: azul marino `#060d1a`, acento `#4d8dff`,
teal `#38bdf8`, tipografía de sistema y el logotipo corporativo. Ninguna carga
CDN, fuentes ni imágenes externas: se abren con doble clic y funcionan sin red.

Abre [`index.html`](index.html) para ver la galería con previsualizaciones reales
y una tabla comparativa.

| # | Propuesta | Tono | Densidad | Idea |
|---|---|---|---|---|
| 01 | [Command Center](01-command-center.html) | Oscuro | Alta | Telemetría a la izquierda, acceso a la derecha |
| 02 | [Editorial claro](02-editorial-claro.html) | Claro | Media | Papel cálido, titulares serif y formulario subrayado |
| 03 | [Aurora Glass](03-aurora-glass.html) | Oscuro | Media | Cristal esmerilado sobre auroras azul/teal |
| 04 | [Soft Clay](04-soft-clay.html) | Claro | Media | Formas redondeadas y sombras suaves |
| 05 | [Swiss Brutal](05-swiss-brutal.html) | Claro | Alta | Retícula suiza, bordes gruesos y tipografía gigante |
| 06 | [Bento Pop](06-bento-pop.html) | Claro | Media | Rejilla bento con estado, gráfico y acceso |
| 07 | [Phosphor Terminal](07-phosphor-terminal.html) | Oscuro | Alta | Consola fósforo donde el formulario es un comando |
| 08 | [Nordic Minimal](08-nordic-minimal.html) | Claro | Baja | Aire, líneas finas y jerarquía tipográfica |
| 09 | [SaaS Indigo](09-saas-indigo.html) | Oscuro | Media | Página de producto con beneficios y prueba social |
| 10 | [Ops Data](10-ops-data.html) | Oscuro | Alta | Matriz de hosts y contadores junto al acceso |

## Criterios comunes

- **Sin textos redundantes.** No aparece «Acceso Administrativo» ni
  «Identifícate para gestionar los equipos»: el título lo aporta la marca y el
  formulario se explica solo.
- **Un único objetivo por pantalla.** El formulario es el foco; el resto es
  contexto operativo (estado, actividad reciente).
- **Accesible de serie.** Etiquetas asociadas, foco visible, `autocomplete` de
  usuario y contraseña, y botón «Ver/Ocultar» con `aria-label`.
- **Responsive.** Una columna por debajo de ~900 px, sin scroll horizontal.
- **Listo para integrar.** Son HTML autocontenidos; el formulario de cada uno
  usa `method="POST"` y los nombres `username`, `password`, `remember`, que son
  los que espera `acc/web/auth.py`.

## Cómo probarlas

```bash
cd docs/propuestas-login
python3 -m http.server 8080
# http://localhost:8080/
```

La que se elija se traslada a `templates/auth/login.html` conservando el token
CSRF (`{{ csrf_token() }}`) y el campo oculto `next`.

# Documentación — Plataforma de automatización de tareas

Índice de la documentación del proyecto.

| Documento | Contenido |
|---|---|
| [README](../README.md) | Visión general, características, configuración y uso |
| [DEPLOYMENT](../DEPLOYMENT.md) | Instalación, producción, systemd, nginx, backups y troubleshooting |
| [DOCKER](DOCKER.md) | Despliegue con Docker Compose, TLS autofirmado, volúmenes y backups |
| [ACTUALIZACION_PRODUCCION](ACTUALIZACION_PRODUCCION.md) | Actualización de una instalación Docker en producción sin Internet, a través de un salto SSH |
| [ARQUITECTURA](ARQUITECTURA.md) | Componentes, flujos, modelo de concurrencia y decisiones de diseño |
| [REFERENCIA](REFERENCIA.md) | Rutas, servicios, modelos, esquema SQLite, variables y playbooks |
| [OPERACION](OPERACION.md) | Runbook: lotes, fallos, rollback, retención y mantenimiento |
| [RECUPERACION_TAPIZ_DCONF](RECUPERACION_TAPIZ_DCONF.md) | Recuperar una estación con el Dock, los iconos o el modo oscuro bloqueados tras aplicar el tapiz |
| [ANSIBLE_REDES](ANSIBLE_REDES.md) | Operaciones de Ansible sobre switches, routers, firewalls y otros equipos de red: conexiones, colecciones, catálogo, ejemplos y diseño para ACC |
| [RENDIMIENTO](RENDIMIENTO.md) | SLO, métricas de latencia por ruta y por lote, y cómo interpretarlas |
| [ANALISIS_Y_RECOMENDACIONES](ANALISIS_Y_RECOMENDACIONES.md) | Análisis profundo por aspecto, riesgos y roadmap |
| [ANALISIS_PROFUNDO_2026-11-06](ANALISIS_PROFUNDO_2026-11-06.md) | Auditoría 2026-11-06, correcciones de alta prioridad aplicadas y roadmap pendiente |
| [AUDITORIA_TECNICA_2026-11-08](AUDITORIA_TECNICA_2026-11-08.md) | Verificación del análisis técnico, hallazgos S/A/T/D abiertos y plan de corrección por bloques |
| [ANALISIS_CALIDAD_ISO_25010](ANALISIS_CALIDAD_ISO_25010.md) | Análisis de brechas frente a ISO/IEC 25010:2023, métricas y plan priorizado |
| [ANALISIS](../ANALISIS.md) | Análisis funcional y espacio de opciones |
| [CHANGELOG](../CHANGELOG.md) | Historial de cambios P0–P4 |
| [Propuestas de interfaz](propuestas-ui/index.html) | Galería con 12 propuestas de UI para Plataforma de automatización de tareas |

## Lectura recomendada

- **Nuevo en el proyecto:** README → ARQUITECTURA → OPERACION.
- **Despliegue:** DEPLOYMENT → REFERENCIA (variables).
- **Actualización en producción:** ACTUALIZACION_PRODUCCION.
- **Desarrollo:** REFERENCIA → ARQUITECTURA → tests.
- **Revisión técnica o priorización:** ANALISIS_Y_RECOMENDACIONES,
  ANALISIS_PROFUNDO_2026-11-06 y AUDITORIA_TECNICA_2026-11-08.

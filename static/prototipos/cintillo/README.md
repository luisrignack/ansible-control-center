# Ejemplo visual · Cintillo de acceso pendiente

`index.html` es una maqueta autocontenida (sin CDN ni peticiones de red) que
muestra cómo ve un administrador el **cintillo naranja** de nuevas cuentas
LDAPS pendientes de rol, junto con la marca «pendiente de rol» en `/usuarios`.

Incluye un selector para previsualizar:

- **1 pendiente**: texto con el nombre del usuario y enlace a `/usuarios`.
- **Varios pendientes**: recuento y lista de usuarios.
- **Sin pendientes**: estado tras asignar un rol; el cintillo desaparece.

También permite alternar entre tema claro y oscuro. Los estilos del cintillo
(`.pending-ribbon`, `.pending-ribbon-text`, `.pending-ribbon-link`) están
copiados de `static/css/app.css`, y el marcado replica el bloque de
`templates/base.html`.

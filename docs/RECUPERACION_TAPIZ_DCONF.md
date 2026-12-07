# Recuperar una estación con el escritorio bloqueado tras aplicar el tapiz

Guía para dejar de nuevo operativa una estación Linux/GNOME en la que, después
de aplicar el tapiz, aparecen estos síntomas:

- no se pueden añadir iconos a la barra (Dock);
- el modo oscuro no se puede activar o aparece bloqueado;
- el Dock no se puede mover ni cambiar de posición;
- otros ajustes del usuario parecen ignorados o “congelados”.

El tapiz en sí no bloquea el escritorio. El problema es el perfil de dconf que
usaba una versión anterior de ACC.

## 1. Causa

GNOME guarda las preferencias del usuario en la base `user-db:user`, declarada
en `/etc/dconf/profile/user`. Una versión anterior del playbook del tapiz podía
crear ese fichero con una sola línea:

```text
system-db:local
```

Sin `user-db:user`, GNOME deja de leer la base del usuario. Por eso los iconos,
la posición del Dock y el modo oscuro parecen bloqueados: no es un bloqueo real,
es que las preferencias ya no se cargan.

Además, al activar `system-db:local`, podían empezar a aplicarse ficheros de
bloqueo (`/etc/dconf/db/local.d/locks/`) que ya estuvieran en la imagen de la
estación.

Desde ACC 0.9.13 el playbook:

- garantiza que `user-db:user` sea la primera línea del perfil;
- publica el tapiz en su propia base `/etc/dconf/db/acc.d/00-acc-tapiz`
  (`system-db:acc`);
- retira el keyfile antiguo `/etc/dconf/db/local.d/00-acc-tapiz`;
- conserva las demás líneas del perfil;
- si el perfil era exactamente `system-db:local`, descarta esa línea para no
  reactivar bloqueos ajenos.

## 2. Antes de empezar

Necesitas acceso por SSH o por consola con un usuario que pueda usar `sudo`.
No hace falta detener la sesión gráfica para los pasos 3 y 4; el cambio se
nota al cerrar y volver a abrir sesión (paso 5).

Haz una copia de seguridad del perfil actual:

```bash
sudo cp -a /etc/dconf/profile/user \
  "/etc/dconf/profile/user.bak.$(date +%Y%m%d%H%M%S)"
```

Si el comando falla porque el fichero no existe, no hay nada que respaldar:
continúa con el paso 3.

## 3. Reparación recomendada: volver a aplicar el tapiz con ACC 0.9.13

Es la opción más segura porque aplica exactamente la misma lógica que el
playbook y deja la estación lista para futuras ejecuciones.

1. Actualiza el control center a la versión 0.9.13 (imagen y contenedor).
2. En la interfaz, abre la tarjeta **Tapiz**.
3. Selecciona la misma imagen y la estación afectada.
4. Pulsa **Ejecutar**.
5. Cierra sesión y vuelve a entrar, o reinicia la estación.

La tarea debe terminar correctamente y el perfil debe quedar con
`user-db:user` como primera línea.

Si la estación la gestiona otra instancia de ACC, actualiza primero esa
instancia con el paquete 0.9.13 y ejecuta el tapiz desde ella.

## 4. Reparación manual por SSH

Usa esta opción si no puedes actualizar el control center ahora mismo o si
prefieres reparar la estación de inmediato.

### 4.1. Inspeccionar el estado

```bash
cat /etc/dconf/profile/user
ls -l /etc/dconf/db/local.d/ /etc/dconf/db/local.d/locks/ 2>/dev/null
grep -R "dash-to-dock\|color-scheme\|favorite-apps\|lockdown" \
  /etc/dconf/db/local.d/ 2>/dev/null
```

Si la primera línea no es `user-db:user`, es el problema descrito.

### 4.2. Reescribir el perfil

El siguiente bloque reproduce la lógica de ACC 0.9.13: pone `user-db:user`
primero, conserva las bases ajenas, elimina duplicados de `acc`, añade
`system-db:acc` y descarta `system-db:local` solo cuando era la única línea.

```bash
sudo python3 - <<'PY'
from pathlib import Path

perfil = Path("/etc/dconf/profile/user")
lineas = []
if perfil.exists():
    lineas = [
        linea.strip()
        for linea in perfil.read_text().splitlines()
        if linea.strip()
    ]

# Perfil creado por una versión anterior de ACC: solo system-db:local.
if lineas == ["system-db:local"]:
    lineas = []

lineas = (
    ["user-db:user"]
    + [l for l in lineas if l not in ("user-db:user", "system-db:acc")]
    + ["system-db:acc"]
)
perfil.write_text("\n".join(lineas) + "\n")
PY
```

Comprueba el resultado:

```bash
cat /etc/dconf/profile/user
```

Debe empezar por `user-db:user` y terminar por `system-db:acc`. Si la estación
tenía otras líneas, como `system-db:site`, siguen presentes.

### 4.3. Mover el keyfile del tapiz y recompilar

No borres el keyfile: contigo se iría el fondo que la estación ya tenía. Pása-
lo a la base `acc` que acabas de activar en el perfil y retira el original:

```bash
sudo mkdir -p /etc/dconf/db/acc.d
sudo install -m 0644 -o root -g root \
  /etc/dconf/db/local.d/00-acc-tapiz \
  /etc/dconf/db/acc.d/00-acc-tapiz
sudo rm -f /etc/dconf/db/local.d/00-acc-tapiz
sudo dconf update
```

Comprueba que el tapiz sigue publicado desde la base nueva:

```bash
dconf read /org/gnome/desktop/background/picture-uri
```

Si la estación nunca recibió el tapiz, el `install` fallará; en ese caso omite
las dos primeras órdenes y ejecuta solo `rm -f` y `dconf update`.

`dconf update` recompila las bases del sistema. No borra los bloqueos que haya
en `local.d/locks/`; solo deja de usar la base `local` si el perfil estaba en
el caso roto.

### 4.4. Reiniciar la sesión gráfica

Cierra sesión y vuelve a entrar. También puedes reiniciar la estación. Si
reinicias el gestor de sesiones, se cerrarán todas las sesiones y se perderá
el trabajo sin guardar:

```bash
# Solo si no hay trabajo sin guardar en ninguna sesión.
sudo systemctl restart gdm
```

En estaciones con otro gestor de sesiones, usa el servicio correspondiente
(`lightdm`, `sddm`, etc.).

## 5. Verificar

Dentro de la sesión gráfica del usuario afectado, abre una terminal y ejecuta:

```bash
gsettings get org.gnome.shell favorite-apps
gsettings get org.gnome.shell.extensions.dash-to-dock dock-position
gsettings get org.gnome.desktop.interface color-scheme
```

Si la sesión sigue abierta y quieres comprobarlo por SSH sin pedir al usuario
que lo haga, usa su bus de sesión (sustituye el UID y el usuario):

```bash
U=usuario; UID_U=$(id -u "$U")
sudo -u "$U" env DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$UID_U/bus" \
  gsettings writable org.gnome.desktop.interface color-scheme
sudo -u "$U" env DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$UID_U/bus" \
  gsettings get org.gnome.shell.extensions.dash-to-dock dock-position
```

`writable` debe devolver `true`. Si devuelve `false`, hay un fichero de
bloqueo en `*/locks/` (§6). Si `favorite-apps` sale vacío aunque el usuario
tenía iconos, el perfil sigue sin `user-db:user`.

Comprueba también en la interfaz:

- se pueden añadir y quitar iconos de la barra;
- el Dock se puede mover;
- el modo oscuro se puede activar y desactivar;
- los cambios sobreviven al cerrar y volver a abrir sesión.

Si el tapiz sigue aplicado, el fondo debe mantenerse tras reiniciar.

## 6. Si los bloqueos persisten

Si después de reparar el perfil siguen apareciendo ajustes bloqueados, revisa
los ficheros de bloqueo de la base local:

```bash
sudo find /etc/dconf/db -path '*/locks/*' -type f -print -exec cat {} \;
```

Un bloqueo en `local.d/locks/` se aplica si `system-db:local` sigue en el
perfil. Esos ficheros no los crea el tapiz: vienen de la imagen o de una
política anterior. Decide si son intencionados antes de tocarlos.

Si confirmas que no los necesitas, retíralos o desactiva la base `local` del
perfil (haz copia antes) y recompila:

```bash
sudo cp -a /etc/dconf/profile/user /etc/dconf/profile/user.bak
sudo sed -i '/^system-db:local$/d' /etc/dconf/profile/user
sudo dconf update
```

Desactivar `system-db:local` también desactiva cualquier otro ajuste de sistema
que viva en esa base. Hazlo solo si sabes qué contiene.

## 7. Revertir el cambio

La copia de seguridad del paso 2 conserva el perfil anterior. Ten en cuenta que,
en la mayoría de los casos, ese perfil anterior era precisamente el roto, así
que restaurarlo reintroduce el problema. Úsalo solo si la reparación provoca
otro fallo distinto:

```bash
sudo cp -a /etc/dconf/profile/user.bak.<fecha> /etc/dconf/profile/user
sudo dconf update
```

Después cierra sesión y vuelve a entrar.

## 8. Recuperar varias estaciones

No hace falta entrar una por una. Con ACC 0.9.13:

1. Actualiza la imagen y el contenedor del control center.
2. Ejecuta la tarea **Tapiz** sobre el grupo o el rango que contenga las
   estaciones afectadas.
3. El playbook repara el perfil en cada estación.
4. Pide a los usuarios cerrar sesión y volver a entrar, o programa un reinicio
   fuera del horario de trabajo.

Si alguna estación no tiene GNOME o no responde, la tarea lo reportará como
fallo sin afectar a las demás.

## 9. Prevención

- Mantén el control center en 0.9.13 o superior.
- No edites `/etc/dconf/profile/user` a mano sin conservar `user-db:user` como
  primera línea.
- Si usas una imagen corporativa con bloqueos en `local.d/locks/`, revisa que
  sean intencionados: ACC ya no activa la base `local` para el tapiz.
- Tras cambiar el tapiz en un lote grande, verifica una estación de muestra
  antes de darlo por terminado.

## 10. Lista rápida

```text
[ ] Copiar /etc/dconf/profile/user
[ ] Comprobar que user-db:user es la primera línea
[ ] Ejecutar el tapiz con ACC 0.9.13 o aplicar el bloque de reparación
[ ] Mover /etc/dconf/db/local.d/00-acc-tapiz a /etc/dconf/db/acc.d/
[ ] Ejecutar dconf update
[ ] Cerrar sesión y volver a entrar
[ ] Verificar iconos, posición del Dock y modo oscuro
```

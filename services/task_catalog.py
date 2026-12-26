"""Catálogo de tareas operativas de Plataforma de automatización de tareas.

La pantalla principal funciona como catálogo: cada tarea de Ansible es una
tarjeta con nombre, descripción y estado. Las tareas en estado ``active``
exponen su configuración y ejecución; las de ``planned`` están anunciadas
pero todavía no tienen playbook integrado.

Añadir una tarea nueva = añadir una entrada aquí (+ su playbook en
``ansible/`` y su página de configuración cuando esté operativa).
"""

import sys
from typing import Any

import config

TASK_ID_ZONA_ALL = "zona-todas"
TASK_ID_KASPERSKY = "kaspersky"
TASK_ID_CONTRASENA = "contrasena"
TASK_ID_TAPIZ = "tapiz"
TASK_ID_APT_UPGRADE = "apt-upgrade"
TASK_ID_FIREWALL = "firewall"

# Tarea por defecto cuando el formulario no envía el campo ``task``.
DEFAULT_TASK_ID = TASK_ID_ZONA_ALL

STATUS_ACTIVE = "active"
STATUS_PLANNED = "planned"

TASK_CATALOG: list[dict[str, Any]] = [
    {
        "id": TASK_ID_ZONA_ALL,
        "name": "Zona horaria",
        "icon": "bi-globe-americas",
        "tone": "blue",
        "summary": (
            "Establece la zona horaria America/Caracas (UTC-4) en las "
            "estaciones: Linux (Ubuntu y derivadas de Debian, via "
            "timedatectl, permanente tras reiniciar) y Windows (tzutil por "
            "WinRM). Antes de cambiar, guarda una copia del archivo "
            "/etc/timezone anterior en el servidor de operación."
        ),
        "playbook": "cambiar_hora.yml",
        "status": STATUS_ACTIVE,
        "min_role": "operator",
        "destructive": False,
        "platforms": ["linux", "windows"],
        "actions": ["TZ"],
        # Valor fijo de esta tarea: America/Caracas (UTC-4). El formulario
        # lo muestra solo lectura; la app lo revalida igual que siempre.
        "fixed_value": "America/Caracas",
        "chips": [
            "Operativa",
            "America/Caracas (UTC-4)",
            "Permanente tras reinicio",
            "Linux + Windows",
        ],
        "steps": [],
    },
    {
        "id": TASK_ID_KASPERSKY,
        "name": "Kaspersky Antivirus",
        "icon": "bi-shield-exclamation",
        "tone": "red",
        "summary": (
            "Desinstala la versión antigua de Kaspersky Endpoint Security e "
            "instala la versión específica indicada en la configuración."
        ),
        "playbook": "kaspersky.yml",
        "status": STATUS_PLANNED,
        "min_role": "admin",
        "destructive": True,
        "platforms": ["linux"],
        "actions": ["TZ", "TIME"],
        "chips": ["En preparación", "2 pasos", "Seguridad"],
        "steps": [
            "Desinstalar la versión en vigor de KES en cada host.",
            "Instalar la versión específica de KES junto al agente de red.",
            "Verificación posterior del producto instalado.",
        ],
    },
    {
        "id": TASK_ID_CONTRASENA,
        "name": "Contraseña administrativa",
        "icon": "bi-key",
        "tone": "amber",
        "summary": (
            "Rota la contraseña de un usuario local en los hosts objetivo. El "
            "operador indica el usuario (ladmin por defecto) y la nueva "
            "contraseña, que debe repetirse para evitar errores de escritura. "
            "En una ejecución manual la contraseña no se persiste; si se "
            "programa, se guarda cifrada y solo se descifra al ejecutar."
        ),
        "playbook": "contrasena.yml",
        "status": STATUS_ACTIVE,
        "min_role": "admin",
        "destructive": True,
        "platforms": ["linux"],
        # Declarativamente admite programación, pero ``task_schedulable`` la
        # bloquea salvo ACC_ALLOW_DESTRUCTIVE_SCHEDULES=1: un disparo
        # desatendido no tiene la doble aprobación de la ejecución manual.
        # La nueva contraseña se guarda cifrada y solo se descifra al disparar.
        "schedulable": True,
        "actions": ["PASSWORD"],
        "chips": [
            "Operativa",
            "Usuario configurable",
            "Contraseña con confirmación",
            "Linux",
        ],
        "steps": [
            "Validar que el usuario exista en la estación.",
            "Comprobar que la nueva contraseña y su repetición coinciden.",
            "Cambiar la contraseña sin mostrarla en la consola ni en los registros.",
            "Verificar que la cuenta queda con una contraseña activa.",
        ],
    },
    {
        "id": TASK_ID_TAPIZ,
        "name": "Tapiz oficial",
        "icon": "bi-image",
        "tone": "teal",
        "summary": (
            "Aplica una imagen de fondo de escritorio en estaciones Linux "
            "con GNOME. La imagen se valida, se copia a la estación y se fija "
            "como valor predeterminado del sistema, por lo que se conserva "
            "tras reiniciar y se aplica a los usuarios que inicien sesión."
        ),
        "playbook": "tapiz.yml",
        "status": STATUS_ACTIVE,
        "min_role": "operator",
        "destructive": False,
        "platforms": ["linux"],
        # La imagen se conserva en el directorio privado de programaciones y
        # se copia a un temporal en cada ejecución.
        "schedulable": True,
        "actions": ["WALLPAPER"],
        "chips": [
            "Operativa",
            "Imagen PNG/JPEG/WebP",
            "Permanente tras reinicio",
            "Linux con GNOME",
        ],
        "steps": [
            "Validar que el archivo sea una imagen admitida.",
            "Copiar la imagen a la estación y fijar permisos.",
            "Publicar el fondo como valor predeterminado y aplicarlo a las sesiones activas.",
        ],
    },
    {
        "id": TASK_ID_APT_UPGRADE,
        "name": "Actualización del sistema",
        "icon": "bi-arrow-repeat",
        "tone": "teal",
        "summary": (
            "Actualiza el índice de paquetes y aplica una actualización "
            "segura (apt-get upgrade) en hosts Linux. No elimina paquetes ni "
            "reinicia: deja constancia de si el host requiere reinicio y "
            "debe ejecutarse dentro de la ventana de mantenimiento."
        ),
        "playbook": "apt_upgrade.yml",
        "status": STATUS_ACTIVE,
        "min_role": "admin",
        "destructive": False,
        "platforms": ["linux"],
        # No transporta archivos ni secretos: puede reutilizar la
        # programación existente (incluido el umbral de espacio).
        "schedulable": True,
        "actions": ["APT"],
        "chips": [
            "Operativa",
            "Actualización segura",
            "Sin reinicio automático",
            "Umbral de espacio configurable",
        ],
        "steps": [
            "Recolectar sistema operativo, RAM, CPU y espacio libre de la estación.",
            "Omitir Ubuntu 20.04, Linux Mint 20, Linux Lite 5 y MX 19: requieren migración de distribución.",
            "Verificar el espacio libre mínimo configurado y la estimación de APT antes de ejecutar.",
            "Actualizar el índice y aplicar apt-get upgrade sin eliminar paquetes ni abrir preguntas interactivas.",
            "Verificar que no quedan paquetes pendientes y avisar si el host requiere reinicio.",
        ],
    },
    {
        "id": TASK_ID_FIREWALL,
        "name": "Firewall",
        "icon": "bi-shield-lock",
        "tone": "amber",
        "summary": (
            "Activa o desactiva el firewall de la estación (ufw en Ubuntu y "
            "derivadas de Debian; firewalld si es el gestor instalado). "
            "También permite añadir una IP o red de confianza: al aplicarla, "
            "el firewall se recarga para que la regla surta efecto de "
            "inmediato."
        ),
        "playbook": "firewall.yml",
        "status": STATUS_ACTIVE,
        "min_role": "admin",
        "destructive": False,
        "platforms": ["linux"],
        # La operación queda guardada como ``enable``, ``disable`` o
        # ``allow:<ip|red>`` y se revalida al disparar el lote.
        "schedulable": True,
        "actions": ["FIREWALL"],
        "chips": [
            "Operativa",
            "Activar / desactivar",
            "Permitir IP o red",
            "Linux (ufw / firewalld)",
        ],
        "steps": [
            "Detectar el gestor de firewall instalado (ufw o firewalld).",
            "Leer el estado actual y las reglas de origen permitidas.",
            "Activar, desactivar o añadir la regla de origen solicitada.",
            "Recargar el firewall y verificar el estado final.",
        ],
    },
]

_CATALOG_INDEX: dict[str, dict[str, Any]] = {task["id"]: task for task in TASK_CATALOG}


def _register_test_task(task: dict[str, Any], monkeypatch) -> None:
    """Registra una tarea temporal (uso exclusivo de las pruebas).

    Ciertas piezas del motor (acción TIME, políticas NTP, RTC) ya no están
    expuestas en el catálogo visible tras la tarjeta única de zona horaria;
    estos tests las cubren registrando una tarea equivalente solo para el
    test, tocando el índice real y la lista de catálogo (también la copia
    ligada por valor en ``app``) con ``monkeypatch`` para que se restaure al
    terminar.
    """
    monkeypatch.setitem(_CATALOG_INDEX, task["id"], task)
    # Se agrega al frente: el fallback del formulario elige la primera
    # tarea activa de la lista.
    new_catalog = [task, *TASK_CATALOG]
    monkeypatch.setattr(sys.modules[__name__], "TASK_CATALOG", new_catalog)
    app_module = sys.modules.get("app")
    if app_module is not None and hasattr(app_module, "TASK_CATALOG"):
        monkeypatch.setattr(app_module, "TASK_CATALOG", new_catalog)


def get_task(task_id: str | None) -> dict[str, Any] | None:
    """Devuelve la entrada del catálogo con ese id, o ``None``."""
    if not task_id:
        return None
    return _CATALOG_INDEX.get(task_id.strip().lower())


def task_schedulable(task: dict[str, Any] | None) -> bool:
    """Indica si la tarea puede programarse con la política vigente.

    Las tareas destructivas requieren una habilitación explícita
    (``ACC_ALLOW_DESTRUCTIVE_SCHEDULES=1``): la doble aprobación de una
    ejecución manual no existe en un disparo desatendido.
    """
    if not task or not task.get("schedulable", True):
        return False
    if not task.get("destructive"):
        return True
    return bool(config.ALLOW_DESTRUCTIVE_SCHEDULES)


def get_task_or_default(task_id: str | None) -> dict[str, Any]:
    """Devuelve la tarea pedida o la tarea por defecto si no existe."""
    return get_task(task_id) or _CATALOG_INDEX[DEFAULT_TASK_ID]


def active_tasks() -> list[dict[str, Any]]:
    return [task for task in TASK_CATALOG if task["status"] == STATUS_ACTIVE]

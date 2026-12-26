"""Configuración de Gunicorn para Plataforma de automatización de tareas.

Se usa un solo worker por defecto porque la ejecución y la cancelación de
trabajos viven en el proceso. Las lecturas de estado y el SSE ya refrescan
desde SQLite, así que subir ``ACC_WORKERS`` es seguro para tráfico de solo
lectura; la cancelación, en cambio, puede no alcanzar al worker que ejecuta.
Para varios workers de ejecución hace falta la cola compartida (fase
posterior). El worker es ``gthread`` para que una conexión SSE abierta no
bloquee el resto de peticiones.
"""

import os

bind = os.environ.get("ACC_BIND", "127.0.0.1:5000")
workers = int(os.environ.get("ACC_WORKERS", "1"))
worker_class = os.environ.get("ACC_GUNICORN_WORKER_CLASS", "gthread")
# Cada conexión SSE ocupa un hilo mientras dura el stream (90 s). Con 4
# usuarios mirando el progreso a la vez, 4 hilos dejaban la web sin margen
# para cargar páginas o cancelar; 8 da holgura sin multiplicar la memoria.
threads = int(os.environ.get("ACC_GUNICORN_THREADS", "8"))
# El SSE espera como máximo 300 s; el timeout debe superarlo para no matar al
# worker en mitad de un stream o de un lote largo.
timeout = int(os.environ.get("ACC_GUNICORN_TIMEOUT", "330"))
graceful_timeout = int(os.environ.get("ACC_GUNICORN_GRACEFUL_TIMEOUT", "30"))
keepalive = 5
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("ACC_LOG_LEVEL", "info").lower()


def when_ready(server) -> None:
    """Avisa si se configuran varios workers (límite conocido, A4).

    El registro de tareas, las consolas y la cancelación viven en la memoria
    de cada proceso. Con más de un worker, una petición de cancelación puede
    llegar a un proceso distinto del que ejecuta el lote y no detenerlo. Hasta
    que exista un TaskStore compartido, el despliegue debe usar un worker.
    """
    if workers > 1:
        server.log.warning(
            "ACC_WORKERS=%s: la cancelación y el estado de las tareas viven en "
            "memoria de cada proceso; con más de un worker una cancelación "
            "puede no alcanzar al lote en ejecución. Usa ACC_WORKERS=1.",
            workers,
        )

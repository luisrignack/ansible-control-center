# tests/test_ansible_runner.py
# Pruebas de inyección segura de credenciales en Ansible.
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import textwrap

import pytest

from services import ansible_runner, password_tester


def _capture_vars_file(
    captured,
    cmd,
    stdout="PLAY ok\nHORA_VERIFIED=true\n",
    **kwargs,
):
    index = cmd.index("--extra-vars")
    argument = cmd[index + 1]
    assert argument.startswith("@")
    vars_path = argument[1:]
    with open(vars_path, "r", encoding="utf-8") as handle:
        captured["vars"] = json.load(handle)
    captured["vars_path"] = vars_path
    captured["cmd"] = cmd
    captured["kwargs"] = kwargs
    return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")


def test_dry_run_does_not_invoke_ansible(monkeypatch):
    monkeypatch.setattr(ansible_runner, "DRY_RUN", True)

    def fail(*_args, **_kwargs):
        raise AssertionError("No debe ejecutarse Ansible en DRY_RUN")

    monkeypatch.setattr(ansible_runner.subprocess, "run", fail)
    result = ansible_runner.run_ansible_playbook(
        host="10.0.0.1",
        user="root",
        action="TZ",
        value="UTC",
        password="clave",
    )
    assert result["success"] is True
    assert result["dry_run"] is True


def test_password_goes_to_secure_extra_vars_file(monkeypatch):
    monkeypatch.setattr(ansible_runner, "DRY_RUN", False)
    captured = {}

    def fake_run(cmd, **kwargs):
        return _capture_vars_file(captured, cmd, **kwargs)

    monkeypatch.setattr(ansible_runner.subprocess, "run", fake_run)
    result = ansible_runner.run_ansible_playbook(
        host="10.0.0.1",
        user="root",
        action="TZ",
        value="Europe/Madrid",
        password="clave-super-secreta",
    )

    assert result["success"] is True
    assert captured["vars"]["ansible_password"] == "clave-super-secreta"
    assert captured["vars"]["ansible_become_password"] == "clave-super-secreta"
    assert captured["vars"]["accion"] == "TZ"
    assert captured["vars"]["valor"] == "Europe/Madrid"
    assert "clave-super-secreta" not in " ".join(captured["cmd"])
    assert not os.path.exists(captured["vars_path"])
    assert captured["kwargs"]["env"]["ANSIBLE_NOCOLOR"] == "1"


def test_legacy_playbook_requires_verification(monkeypatch):
    """Un returncode 0 sin HORA_VERIFIED (o con false) no puede ser éxito."""
    monkeypatch.setattr(ansible_runner, "DRY_RUN", False)

    for stdout in ("ok", "HORA_VERIFIED=false"):

        def fake_run(cmd, stdout=stdout, **_kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

        monkeypatch.setattr(ansible_runner.subprocess, "run", fake_run)
        result = ansible_runner.run_ansible_playbook(
            host="10.0.0.1",
            user="root",
            action="TZ",
            value="UTC",
            password="clave",
        )

        assert result["success"] is False
        assert result["error"]


def test_apply_host_retries_with_other_sudo_password(monkeypatch):
    """Una contraseña de ``sudo`` distinta de la de SSH no pierde el host."""
    monkeypatch.setattr(ansible_runner, "DRY_RUN", False)
    seen = []

    def fake_invoke(**kwargs):
        seen.append(kwargs["become_password"])
        if len(seen) == 1:
            return subprocess.CompletedProcess(
                ["ansible-playbook"],
                2,
                stdout="fatal: [10.0.0.5]: FAILED! => Incorrect sudo password\n",
                stderr="",
            )
        return subprocess.CompletedProcess(
            ["ansible-playbook"],
            0,
            stdout=(
                "HORA_BEFORE_B64=e30=\nHORA_STATE_B64=e30=\n"
                "HORA_CHANGED=true\nHORA_VERIFIED=true\n"
                "HORA_ERRORS_B64=\nHORA_WARNINGS_B64=\n"
            ),
            stderr="",
        )

    monkeypatch.setattr(ansible_runner, "_invoke_playbook", fake_invoke)
    result = ansible_runner.apply_host(
        "10.0.0.5",
        "admin",
        "TZ",
        "America/Havana",
        password="clave-ssh",
        become_passwords=["clave-ssh", "clave-sudo"],
    )

    assert result["success"] is True, result
    assert seen == ["clave-ssh", "clave-sudo"]


def test_apply_host_does_not_retry_on_other_errors(monkeypatch):
    monkeypatch.setattr(ansible_runner, "DRY_RUN", False)
    seen = []

    def fake_invoke(**kwargs):
        seen.append(kwargs["become_password"])
        return subprocess.CompletedProcess(
            ["ansible-playbook"],
            2,
            stdout="fatal: [10.0.0.5]: FAILED! => timeout connecting\n",
            stderr="",
        )

    monkeypatch.setattr(ansible_runner, "_invoke_playbook", fake_invoke)
    result = ansible_runner.apply_host(
        "10.0.0.5",
        "admin",
        "TZ",
        "America/Havana",
        password="clave-ssh",
        become_passwords=["clave-sudo"],
    )

    assert result["success"] is False
    assert seen == ["clave-ssh"]


def test_missing_password_fails_without_invoking_ansible(monkeypatch):
    monkeypatch.setattr(ansible_runner, "DRY_RUN", False)

    def fail(*_args, **_kwargs):
        raise AssertionError("No debe ejecutarse Ansible sin contraseña")

    monkeypatch.setattr(ansible_runner.subprocess, "run", fail)
    result = ansible_runner.run_ansible_playbook(
        host="10.0.0.1",
        user="root",
        action="TZ",
        value="UTC",
    )
    assert result["success"] is False
    assert "contraseña" in result["error"].lower()


def test_ping_runs_even_in_dry_run(monkeypatch):
    """El ping es de solo lectura: DRY RUN no debe fingir credenciales válidas."""
    monkeypatch.setattr(password_tester, "DRY_RUN", True)
    captured = {}

    def fake_run(cmd, **kwargs):
        return _capture_vars_file(
            captured,
            cmd,
            stdout='10.0.0.2 | SUCCESS => {"ping": "pong"}\n',
            **kwargs,
        )

    monkeypatch.setattr(password_tester.subprocess, "run", fake_run)
    result = password_tester.test_ansible_ping(
        host="10.0.0.2", user="ubuntu", password="clave-ping"
    )

    assert result["success"] is True
    assert result.get("dry_run") is not True
    assert captured["vars"]["ansible_password"] == "clave-ping"
    # El ping corre con become: sin esta clave una contraseña válida falla en
    # sudo y se reportaría como "Sin acceso".
    assert captured["vars"]["ansible_become_password"] == "clave-ping"


def test_ping_uses_extra_vars_and_cleans_up(monkeypatch):
    monkeypatch.setattr(password_tester, "DRY_RUN", False)
    captured = {}

    def fake_run(cmd, **kwargs):
        return _capture_vars_file(
            captured,
            cmd,
            stdout='10.0.0.2 | SUCCESS => {"ping": "pong"}\n',
            **kwargs,
        )

    monkeypatch.setattr(password_tester.subprocess, "run", fake_run)
    result = password_tester.test_ansible_ping(
        host="10.0.0.2", user="ubuntu", password="clave-ping"
    )

    assert result["success"] is True
    assert captured["vars"]["ansible_password"] == "clave-ping"
    assert captured["vars"]["ansible_become_password"] == "clave-ping"
    assert "clave-ping" not in " ".join(captured["cmd"])
    assert not os.path.exists(captured["vars_path"])


def test_ping_uses_explicit_inventory_and_supported_timeout(monkeypatch):
    """La CLI ad-hoc necesita -i y -T; --connect-timeout no es válido."""
    monkeypatch.setattr(password_tester, "DRY_RUN", False)
    captured = {}

    def fake_run(cmd, **_kwargs):
        captured["cmd"] = cmd
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout='10.0.0.2 | SUCCESS => {"ping": "pong"}\n',
            stderr="",
        )

    monkeypatch.setattr(password_tester.subprocess, "run", fake_run)
    result = password_tester.test_ansible_ping(
        host="10.0.0.2", user="ubuntu", password="clave-ping"
    )

    assert result["success"] is True
    cmd = captured["cmd"]
    assert cmd[cmd.index("-i") + 1] == "10.0.0.2,"
    assert cmd[cmd.index("-T") + 1] == str(password_tester.CONNECT_TIMEOUT)
    assert "--connect-timeout" not in cmd


def test_ping_zero_exit_without_success_marker_is_failure(monkeypatch):
    """Un código 0 sin SUCCESS no confirma que el host fuera alcanzable."""
    monkeypatch.setattr(password_tester, "DRY_RUN", False)

    def fake_run(cmd, **_kwargs):
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout="[WARNING]: Could not match supplied host pattern\n",
            stderr="",
        )

    monkeypatch.setattr(password_tester.subprocess, "run", fake_run)
    result = password_tester.test_ansible_ping(
        host="10.0.0.4", user="ubuntu", password="clave"
    )

    assert result["success"] is False
    assert "Could not match" in result["error"]


def test_ping_nonzero_exit_is_failure(monkeypatch):
    monkeypatch.setattr(password_tester, "DRY_RUN", False)

    def fake_run(cmd, **_kwargs):
        return subprocess.CompletedProcess(cmd, 255, stdout="", stderr="UNREACHABLE")

    monkeypatch.setattr(password_tester.subprocess, "run", fake_run)
    result = password_tester.test_ansible_ping(
        host="10.0.0.3", user="ubuntu", password="clave"
    )
    assert result["success"] is False
    assert "UNREACHABLE" in result["error"]


def test_streaming_callback_receives_ansible_output(tmp_path, monkeypatch):
    script = tmp_path / "fake_playbook.py"
    script.write_text(
        textwrap.dedent("""
            import sys
            print("PLAY [hora]")
            print("TASK [leer estado]")
            print("ok: [10.0.0.1]")
            """),
        encoding="utf-8",
    )
    monkeypatch.setattr(ansible_runner, "BIN_ANSIBLE_PLAYBOOK", sys.executable)
    lines = []

    process = ansible_runner._invoke_playbook(
        host="10.0.0.1",
        user="root",
        password="clave-secreta",
        playbook_path=str(script),
        extra_vars={},
        timeout=10,
        line_callback=lines.append,
    )

    assert process.returncode == 0
    assert "PLAY [hora]" in process.stdout
    assert "TASK [leer estado]" in process.stdout
    assert lines == ["PLAY [hora]", "TASK [leer estado]", "ok: [10.0.0.1]"]


def test_streaming_timeout_kills_process(tmp_path, monkeypatch):
    script = tmp_path / "slow_playbook.py"
    script.write_text(
        "import time\nprint('inicio', flush=True)\ntime.sleep(30)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ansible_runner, "BIN_ANSIBLE_PLAYBOOK", sys.executable)
    lines = []

    with pytest.raises(subprocess.TimeoutExpired):
        ansible_runner._invoke_playbook(
            host="10.0.0.1",
            user="root",
            password="clave",
            playbook_path=str(script),
            extra_vars={},
            timeout=0.2,
            line_callback=lines.append,
        )

    assert lines == ["inicio"]


def test_streaming_output_buffer_is_bounded(monkeypatch):
    """Solo se conservan las últimas líneas; el callback recibe todas."""
    monkeypatch.setattr(ansible_runner, "MAX_OUTPUT_BUFFER_LINES", 100)
    total = 150

    class FakeProcess:
        def __init__(self):
            self.stdout = io.StringIO(
                "".join(f"line-{index}\n" for index in range(total))
            )

        def wait(self, timeout=None):
            return 0

        def kill(self):  # pragma: no cover - no se usa en este caso
            pass

    monkeypatch.setattr(
        ansible_runner.subprocess, "Popen", lambda *a, **k: FakeProcess()
    )
    seen = []
    process = ansible_runner._run_streaming(["fake"], {}, 5, seen.append)

    assert len(seen) == total
    kept = process.stdout.splitlines()
    assert len(kept) == 100
    assert kept[0] == f"line-{total - 100}"
    assert kept[-1] == f"line-{total - 1}"


def test_ansible_environment_uses_writable_ssh_control_path(monkeypatch):
    """En raíz de solo lectura, ControlPath debe quedar en /tmp."""
    monkeypatch.delenv("ANSIBLE_SSH_CONTROL_PATH_DIR", raising=False)

    env = ansible_runner.ansible_environment()

    assert env["ANSIBLE_SSH_CONTROL_PATH_DIR"] == "/tmp/ansible-ssh-cp"


def test_ansible_environment_respects_explicit_ssh_control_path(monkeypatch):
    monkeypatch.setenv("ANSIBLE_SSH_CONTROL_PATH_DIR", "/tmp/custom-cp")

    env = ansible_runner.ansible_environment()

    assert env["ANSIBLE_SSH_CONTROL_PATH_DIR"] == "/tmp/custom-cp"


def test_ansible_environment_accept_new_registers_first_contact(monkeypatch):
    """accept-new evita el prompt sin desactivar la detección de cambios."""
    monkeypatch.setattr(ansible_runner, "SSH_HOST_KEY_POLICY", "accept-new")
    monkeypatch.setattr(ansible_runner, "HOST_KEY_CHECKING", True)

    env = ansible_runner.ansible_environment()

    assert env["ANSIBLE_HOST_KEY_CHECKING"] == "True"
    assert env["ANSIBLE_SSH_COMMON_ARGS"] == "-o StrictHostKeyChecking=accept-new"


def test_ansible_environment_strict_policy_discards_inherited_accept_new(
    monkeypatch,
):
    """La política configurada manda sobre un ANSIBLE_SSH_COMMON_ARGS heredado."""
    monkeypatch.setattr(ansible_runner, "SSH_HOST_KEY_POLICY", "strict")
    monkeypatch.setenv("ANSIBLE_SSH_COMMON_ARGS", "-o StrictHostKeyChecking=accept-new")

    env = ansible_runner.ansible_environment()

    assert "ANSIBLE_SSH_COMMON_ARGS" not in env

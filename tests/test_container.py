import subprocess

import pytest

from core import container


@pytest.fixture(autouse=True)
def no_subprocess(monkeypatch):
    def boom(*_a, **_kw):
        raise AssertionError("subprocess must not be called")

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)


@pytest.mark.parametrize(
    ("java", "tag"),
    [
        (None, "tlauncher-java:21"),
        ("21", "tlauncher-java:21"),
        ("25", "tlauncher-java:25"),
        (25, "tlauncher-java:25"),
        ("17", "tlauncher-java:21"),
    ],
)
def test_image_tag(java, tag):
    assert container.image_tag(java) == tag


def test_build_image_command():
    assert container.build_image_command("podman", "25") == [
        "podman",
        "build",
        "--pull",
        "--build-arg",
        "JAVA_VERSION=25",
        "-t",
        "tlauncher-java:25",
        "-f",
        "Containerfile",
        ".",
    ]


def test_build_image_command_normalises_java():
    cmd = container.build_image_command("docker", "11")
    assert cmd[0] == "docker"
    assert "JAVA_VERSION=21" in cmd
    assert cmd[cmd.index("-t") + 1] == "tlauncher-java:21"


WSLG_CONF = {"runtime": "podman", "display": "wslg", "java": "21", "memory": "4g"}


@pytest.fixture
def fake_runtime(monkeypatch):
    """Compose always exits 0; `inspect` reports the given states in order (last one sticks)."""
    states = []

    def run(cmd, **_kw):
        if "inspect" in cmd:
            state = states.pop(0) if len(states) > 1 else states[0]
            return subprocess.CompletedProcess(cmd, 0 if state else 1, state + "\n", "")
        return subprocess.CompletedProcess(cmd, 0, "tlauncher", "IPAM error")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(container, "build_compose_env", lambda _c: {})
    monkeypatch.setattr(container, "pin_installed_packs", lambda: None)
    monkeypatch.setattr(container.time, "sleep", lambda _s: None)
    return states


@pytest.mark.parametrize(
    ("states", "ok"),
    [(["running"], True), (["created"], False), (["running", "exited"], False), ([""], False)],
)
def test_detached_start_checks_the_container(fake_runtime, states, ok):
    fake_runtime.extend(states)
    lines = []
    manager = container.ContainerManager(WSLG_CONF)
    assert manager.start(detached=True, output_callback=lines.append) is ok
    assert ("IPAM error" in lines) is not ok


@pytest.mark.parametrize(("state", "running"), [("running", True), ("created", False)])
def test_status_ignores_containers_that_are_not_running(fake_runtime, state, running):
    fake_runtime.append(state)
    assert container.ContainerManager(WSLG_CONF).is_running() is running

import pytest

from core import validator
from core.validator import COMPOSE_V2_MISSING, PODMAN_SOCKET_DOWN


@pytest.fixture
def detection(monkeypatch):
    state = {"provider": "", "legacy": False, "socket": False}
    monkeypatch.delenv("PODMAN_COMPOSE_PROVIDER", raising=False)
    monkeypatch.setattr(validator, "detect_compose_provider", lambda _r: state["provider"])
    monkeypatch.setattr(validator, "has_legacy_podman_compose", lambda: state["legacy"])
    monkeypatch.setattr(validator, "podman_socket_ready", lambda: state["socket"])
    return state


def check(runtime="podman"):
    return validator._check_compose_provider({"runtime": runtime})


def test_docker_needs_no_provider(detection):
    assert check("docker") == []


def test_podman_compose_is_fine_on_its_own(detection):
    detection["legacy"] = True
    assert check() == []


def test_docker_compose_with_socket_is_fine(detection):
    detection["provider"] = "/usr/bin/docker-compose"
    detection["socket"] = True
    assert check() == []


def test_docker_compose_without_socket_is_an_error(detection):
    detection["provider"] = "/home/u/.local/bin/docker-compose"
    (issue,) = check()
    assert issue.code == PODMAN_SOCKET_DOWN
    assert issue.is_blocking()
    assert "podman.socket" in issue.fix_hint
    assert "podman-compose" in issue.fix_hint


def test_podman_compose_wins_even_without_socket(detection):
    detection["legacy"] = True
    detection["provider"] = "/home/u/.local/bin/docker-compose"
    assert check() == []


def test_env_override_skips_detection(detection, monkeypatch):
    monkeypatch.setenv("PODMAN_COMPOSE_PROVIDER", "/my/compose")
    monkeypatch.setattr(
        validator, "detect_compose_provider", lambda _r: pytest.fail("should not detect")
    )
    assert check() == []


def test_nothing_installed_is_an_error(detection):
    (issue,) = check()
    assert issue.code == COMPOSE_V2_MISSING
    assert issue.level == "error"
    assert issue.is_blocking()
    assert "podman-compose" in issue.fix_hint


def test_missing_compose_file_is_blocking():
    conf = {"runtime": "podman", "gpu": "voodoo", "display": "x11", "audio": "none"}
    (issue,) = validator._check_compose_files(conf)
    assert issue.is_blocking()
    assert "compose.voodoo.yaml" in issue.message


def test_wslg_skips_gpu_and_audio_checks():
    conf = {"runtime": "podman", "gpu": "nvidia", "display": "wslg", "audio": "pulseaudio"}
    assert validator._check_gpu(conf) == []
    assert validator._check_audio(conf) == []


def test_xhost_skipped_when_disabled():
    conf = {"runtime": "podman", "display": "x11", "auto_xhost": False}
    assert validator._check_xhost(conf) == []
    assert validator.run_xhost_if_needed(conf) is True


@pytest.mark.parametrize(
    ("runtime", "uid", "v2", "warns"),
    [
        ("podman", 1000, False, True),
        ("podman", 1000, True, False),
        ("podman", 0, False, False),
        ("docker", 1000, False, False),
    ],
)
def test_unenforced_limits_warning(monkeypatch, tmp_path, runtime, uid, v2, warns):
    marker = tmp_path / "cgroup.controllers"
    if v2:
        marker.touch()
    monkeypatch.setattr(validator, "CGROUP_V2_MARKER", marker)
    monkeypatch.setattr(validator.os, "geteuid", lambda: uid)
    issues = validator._check_resource_limits({"runtime": runtime})
    assert [i.code for i in issues] == ([validator.LIMITS_NOT_ENFORCED] if warns else [])
    assert not any(i.is_blocking() for i in issues)


@pytest.mark.parametrize(
    ("display", "rendering", "driver", "warns"),
    [
        ("wslg", "gpu", False, True),
        ("wslg", "gpu", True, False),
        ("wslg", "auto", False, False),
        ("x11", "gpu", False, False),
    ],
)
def test_wsl_gpu_needs_driver_support(monkeypatch, tmp_path, display, rendering, driver, warns):
    folder = tmp_path / "iigd_dch.inf_amd64_1"
    folder.mkdir()
    (folder / ("libigd12umd64.so" if driver else "igd12umd64.dll")).touch()
    monkeypatch.setattr(validator, "WSL_DRIVERS_DIR", tmp_path)
    issues = validator._check_wsl_rendering({"display": display, "rendering": rendering})
    assert [i.code for i in issues] == ([validator.WSL_GPU_UNSUPPORTED] if warns else [])

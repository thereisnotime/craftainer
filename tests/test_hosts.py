import subprocess

import pytest

from core import composer, config, container, hosts


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("example.com", "example.com"),
        (" Example.COM. ", "example.com"),
        ("*.example.com", "example.com"),
        ("https://user@cdn.example.com:8443/a?b#c", "cdn.example.com"),
        ("play.example.com:25565", "play.example.com"),
        ("_minecraft._tcp.example.com", "_minecraft._tcp.example.com"),
        ("bücher.example", "xn--bcher-kva.example"),
        ("localhost", ""),
        ("1.2.3.4", ""),
        ("::1", ""),
        ("", ""),
        (None, ""),
        ("-bad.example", ""),
        ("a" * 64 + ".com", ""),
    ],
)
def test_normalize_host(value, expected):
    assert hosts.normalize_host(value) == expected


@pytest.mark.parametrize(
    "evil",
    [
        "a.com\nserver=6.6.6.6",
        "a.com/6.6.6.6",
        "a.com\r\nconf-file=/etc/passwd",
        "a.com #x",
        "#",
        "a.com,b.com",
        "a.com\x00",
        "$(id).com",
    ],
)
def test_hostnames_cannot_inject_dnsmasq_options(evil):
    conf = hosts.dnsmasq_conf(
        {"host_filter": "allow", "blocked_hosts": {evil: True}, "allowed_hosts": {evil: True}},
        ["9.9.9.9"],
    )
    assert "6.6.6.6" not in conf
    assert "conf-file" not in conf
    assert all(ch.isprintable() for line in conf.splitlines() for ch in line)
    assert "$(" not in conf


@pytest.mark.parametrize(
    ("value", "expected"),
    [("block", "block"), (" Allow ", "allow"), (False, "off"), (None, "off"), ("x", "off")],
)
def test_normalize_host_filter(value, expected):
    assert hosts.normalize_host_filter(value) == expected


def test_presets_are_ticked_until_saved_otherwise():
    merged = hosts.normalize_hosts({"stat.fastrepo.org": False, "x.com": True}, hosts.BLOCK_PRESETS)
    assert merged["securelogger.top"] is True
    assert merged["stat.fastrepo.org"] is False
    assert merged["x.com"] is True
    assert hosts.normalize_hosts(["y.com"], ()) == {"y.com": True}
    assert hosts.normalize_hosts("junk", ()) == {}


def test_every_preset_is_a_valid_hostname():
    for host, _note in (*hosts.BLOCK_PRESETS, *hosts.ALLOW_PRESETS):
        assert hosts.normalize_host(host) == host


def test_block_mode_forwards_everything_else():
    lines = hosts.dnsmasq_conf(
        {"host_filter": "block", "blocked_hosts": {"securelogger.net": False}}, ["9.9.9.9"]
    ).splitlines()
    assert "server=9.9.9.9" in lines
    assert "address=/securelogger.top/" in lines
    assert "address=/securelogger.net/" not in lines
    assert "address=/#/" not in lines


def test_allow_mode_refuses_by_default_and_blocked_hosts_win():
    lines = hosts.dnsmasq_conf(
        {
            "host_filter": "allow",
            "blocked_hosts": {"evil.com": True},
            "allowed_hosts": {"cdn.evil.com": True, "notevil.com": True, "mojang.com": False},
        },
        ["9.9.9.9", "8.8.8.8"],
    ).splitlines()
    assert "address=/#/" in lines
    assert not [ln for ln in lines if ln.startswith("server=") and not ln.startswith("server=/")]
    assert "server=/notevil.com/9.9.9.9" in lines
    assert "server=/notevil.com/8.8.8.8" in lines
    assert not any("cdn.evil.com" in ln or "mojang.com" in ln for ln in lines)
    assert "address=/evil.com/" in lines


def test_upstream_dns_skips_loopback_stubs(tmp_path):
    stub, real = tmp_path / "stub", tmp_path / "real"
    stub.write_text("nameserver 127.0.0.53\nnameserver fe80::1%eth0\nnameserver junk\noptions x\n")
    real.write_text("# c\nnameserver 192.168.1.1\nnameserver 2001:db8::1\n")
    assert hosts.upstream_dns((stub, real)) == ["192.168.1.1", "2001:db8::1"]
    assert hosts.upstream_dns((stub, tmp_path / "missing")) == list(hosts.FALLBACK_DNS)


@pytest.mark.parametrize("display", ["x11", "wslg"])
def test_overlay_only_when_on(display):
    conf = {"runtime": "podman", "gpu": "amd", "display": display, "audio": "none"}
    assert "compose.hostfilter.yaml" not in composer.get_compose_files(conf)
    for mode in ("block", "allow"):
        files = composer.get_compose_files({**conf, "host_filter": mode})
        assert files[-1] == "compose.hostfilter.yaml"
        assert composer.validate_compose_files_exist({**conf, "host_filter": mode})[0]


def test_merge_keeps_an_unquoted_yaml_off():
    assert config.merge_config({}, {"host_filter": False})["host_filter"] == "off"


def test_start_writes_the_files_or_does_not_start(tmp_path, monkeypatch):
    ran = []

    def run(cmd, **_kw):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "running\n", "")

    monkeypatch.setattr(container.subprocess, "run", run)
    monkeypatch.setattr(container.time, "sleep", lambda _s: None)
    monkeypatch.setattr(container, "HOST_FILTER_DIR", tmp_path / "hf")
    conf = {"runtime": "docker", "display": "wslg", "host_filter": "block"}
    assert container.ContainerManager(conf).start(detached=True)
    assert (tmp_path / "hf" / "resolv.conf").read_text() == "nameserver 127.0.0.1\n"
    assert "address=/securelogger.top/" in (tmp_path / "hf" / "dnsmasq.conf").read_text()

    ran.clear()
    (tmp_path / "file").touch()
    monkeypatch.setattr(container, "HOST_FILTER_DIR", tmp_path / "file" / "hf")
    lines = []
    assert not container.ContainerManager(conf).start(detached=True, output_callback=lines.append)
    assert not ran
    assert "host filter" in lines[0]

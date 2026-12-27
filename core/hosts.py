"""
Host filter for the TLauncher container.

Block mode refuses the ticked hosts; allow mode refuses everything except the ticked
hosts (blocked hosts still win). It works at DNS level: compose.hostfilter.yaml mounts
a resolv.conf that points at a dnsmasq started by entrypoint.sh, using the config
written here. Each entry covers its subdomains too. Software that connects straight to
an IP address, or brings its own DNS, is not stopped by this.
"""

import ipaddress
import re
from pathlib import Path
from typing import Any

HOST_FILTER_MODES = ("off", "block", "allow")
DEFAULT_HOST_FILTER = "off"

# (host, what it is). Seen in TLauncher's own logs; neither the game nor the
# launcher's downloads need them.
BLOCK_PRESETS = (
    ("securelogger.top", "contacted by TLauncher, owner unknown"),
    ("securelogger.net", "contacted by TLauncher, owner unknown"),
    ("advancedrepository.net", "contacted by TLauncher over plain http"),
    ("stat.fastrepo.org", "TLauncher statistics"),
)
ALLOW_PRESETS = (
    ("mojang.com", "Minecraft files and login"),
    ("minecraft.net", "Minecraft files"),
    ("minecraftservices.com", "Minecraft login and skins"),
    ("live.com", "Microsoft login"),
    ("microsoftonline.com", "Microsoft login"),
    ("xboxlive.com", "Microsoft login"),
    ("tlauncher.org", "TLauncher"),
    ("tlauncher.ru", "TLauncher"),
    ("tl.vg", "TLauncher downloads"),
    ("fastrepo.org", "TLauncher downloads"),
    ("neoforged.net", "NeoForge"),
    ("minecraftforge.net", "Forge"),
    ("fabricmc.net", "Fabric"),
    ("quiltmc.org", "Quilt"),
    ("modrinth.com", "Modrinth mods"),
    ("curseforge.com", "CurseForge mods"),
    ("forgecdn.net", "CurseForge downloads"),
)

# Used only when the host's own DNS servers can't be reached from a container.
FALLBACK_DNS = ("1.1.1.1", "9.9.9.9")
_RESOLV_CONFS = (Path("/etc/resolv.conf"), Path("/run/systemd/resolve/resolv.conf"))

_LABEL = r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?"
_HOST_RE = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")


def normalize_host_filter(value) -> str:
    """Return a supported mode; unquoted `off` in YAML arrives as False."""
    value = str(value or "").strip().lower()
    return value if value in HOST_FILTER_MODES else DEFAULT_HOST_FILTER


def normalize_host(value) -> str:
    """Turn user input (host, *.host or a pasted URL) into a plain hostname, or "" if invalid.

    The result ends up in dnsmasq's config, so nothing but a strict hostname gets through.
    """
    host = str(value or "").strip().lower()
    host = re.sub(r"^[a-z][a-z0-9+.-]*://", "", host)
    host = re.split(r"[/?#]", host, maxsplit=1)[0].rsplit("@", 1)[-1]
    host = re.sub(r":\d+$", "", host).removeprefix("*.").removesuffix(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return ""
    if len(host) > 253 or not _HOST_RE.fullmatch(host) or host.rsplit(".", 1)[-1].isdigit():
        return ""
    return host


def normalize_hosts(saved, presets) -> dict[str, bool]:
    """Presets (ticked unless saved otherwise) followed by the user's own hosts."""
    hosts = {host: True for host, _note in presets}
    if isinstance(saved, (list, tuple)):
        saved = {str(host): True for host in saved}
    if isinstance(saved, dict):
        for name, enabled in saved.items():
            host = normalize_host(name)
            if host:
                hosts[host] = bool(enabled)
    return hosts


def _covered(host: str, by: list[str]) -> bool:
    return any(host == other or host.endswith("." + other) for other in by)


def upstream_dns(paths=_RESOLV_CONFS) -> list[str]:
    """DNS servers the container can use: the host's, minus loopback stubs."""
    for path in paths:
        try:
            lines = path.read_text().splitlines()
        except OSError:
            continue
        servers = []
        for line in lines:
            parts = line.split()
            if len(parts) < 2 or parts[0] != "nameserver":
                continue
            try:
                address = ipaddress.ip_address(parts[1])
            except ValueError:
                continue
            if not (address.is_loopback or address.is_unspecified or address.is_link_local):
                servers.append(str(address))
        if servers:
            return servers
    return list(FALLBACK_DNS)


def dnsmasq_conf(config: dict[str, Any], servers: list[str]) -> str:
    """Build the dnsmasq config for the current mode and ticked hosts."""
    blocked = [
        h for h, on in normalize_hosts(config.get("blocked_hosts"), BLOCK_PRESETS).items() if on
    ]
    lines = [
        "no-resolv",
        "no-hosts",
        "listen-address=127.0.0.1",
        "bind-interfaces",
        "cache-size=1000",
        "log-queries",  # entrypoint.sh turns these into "refused <host>" lines
        "log-facility=-",
    ]
    if normalize_host_filter(config.get("host_filter")) == "allow":
        allowed = normalize_hosts(config.get("allowed_hosts"), ALLOW_PRESETS)
        lines.append("address=/#/")
        for host, on in allowed.items():
            # dnsmasq prefers the longest match, so drop anything under a blocked host.
            if on and not _covered(host, blocked):
                lines += [f"server=/{host}/{server}" for server in servers]
    else:
        lines += [f"server={server}" for server in servers]
    lines += [f"address=/{host}/" for host in blocked]
    return "\n".join(lines) + "\n"


def write_filter_files(config: dict[str, Any], folder: Path) -> None:
    """Write the files compose.hostfilter.yaml mounts. Does nothing when the filter is off."""
    if normalize_host_filter(config.get("host_filter")) == "off":
        return
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "resolv.conf").write_text("nameserver 127.0.0.1\n")
    (folder / "dnsmasq.conf").write_text(dnsmasq_conf(config, upstream_dns()))

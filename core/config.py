"""
Configuration management module for Craftainer.
Handles loading, saving, and merging user preferences.
"""

from pathlib import Path
from typing import Any

import yaml

from .hosts import (
    ALLOW_PRESETS,
    BLOCK_PRESETS,
    DEFAULT_HOST_FILTER,
    HOST_FILTER_MODES,
    normalize_host_filter,
    normalize_hosts,
)

# Configuration file location
CONFIG_DIR = Path.home() / ".config" / "minecraft-launcher"
CONFIG_FILE = CONFIG_DIR / "config.yaml"
# Generated at every start when the host filter is on (see core/hosts.py)
HOST_FILTER_DIR = CONFIG_DIR / "host-filter"

# Java inside the container image. It runs the TLauncher app itself; the game
# uses per-version runtimes TLauncher downloads into home/runtime/, so this
# doesn't need to match your Minecraft version. Each choice gets its own image
# tag (tlauncher-java:<ver>) and only the selected one is ever built.
JAVA_VERSIONS = ("21", "25")
DEFAULT_JAVA = "21"


def normalize_java(value) -> str:
    """Return a supported Java version string, falling back to the default."""
    value = str(value or "").strip()
    return value if value in JAVA_VERSIONS else DEFAULT_JAVA


# Container memory cap (compose mem_limit). This is the ceiling for the whole
# container; the game's own heap (-Xmx) is still set in TLauncher's settings
# and has to stay below it.
MEMORY_LIMITS = ("4g", "6g", "8g", "12g", "16g")
DEFAULT_MEMORY = "8g"


def normalize_memory(value) -> str:
    """Return a supported memory limit (e.g. '8g'), falling back to the default."""
    value = str(value or "").strip().lower()
    if value.isdigit():
        value += "g"
    return value if value in MEMORY_LIMITS else DEFAULT_MEMORY


# What draws the game on WSLg: "auto" lets Mesa decide, "gpu" forces its Direct3D 12
# driver, "cpu" forces software rendering. Which is faster depends on the PC, as WSLg
# copies every GPU frame back to show it. Ignored on Linux.
RENDERING_MODES = ("auto", "gpu", "cpu")
DEFAULT_RENDERING = "auto"


def normalize_rendering(value) -> str:
    """Return a supported rendering mode, falling back to the default."""
    value = str(value or "").strip().lower()
    return value if value in RENDERING_MODES else DEFAULT_RENDERING


def normalize_tray(value) -> bool:
    """Tray icon setting as a bool; accepts YAML bools and on/off/yes/no/1/0 strings."""
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def load_config() -> dict[str, Any]:
    """
    Load saved configuration from file.

    Returns:
        dict: Saved configuration, or empty dict if file doesn't exist
    """
    if not CONFIG_FILE.exists():
        return {}

    try:
        with open(CONFIG_FILE) as f:
            config = yaml.safe_load(f) or {}
            # Ensure all expected keys exist with empty string defaults
            return {
                "runtime": config.get("runtime", ""),
                "gpu": config.get("gpu", ""),
                "display": config.get("display", ""),
                "audio": config.get("audio", ""),
                "java": config.get("java", ""),
                "memory": config.get("memory", ""),
                "rendering": config.get("rendering", ""),
                "auto_xhost": config.get("auto_xhost", True),
                "tray": normalize_tray(config.get("tray", False)),
                "host_filter": normalize_host_filter(config.get("host_filter")),
                "blocked_hosts": config.get("blocked_hosts") or {},
                "allowed_hosts": config.get("allowed_hosts") or {},
            }
    except Exception as e:
        print(f"Warning: Could not load config file: {e}")
        return {}


def save_config(config: dict[str, Any]) -> bool:
    """
    Save configuration to file.

    Args:
        config: Configuration dictionary to save

    Returns:
        bool: True if successful, False otherwise
    """
    try:
        # Create config directory if it doesn't exist
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)

        # Filter out None values and convert to save format
        save_data = {
            "runtime": config.get("runtime", ""),
            "gpu": config.get("gpu", ""),
            "display": config.get("display", ""),
            "audio": config.get("audio", ""),
            "java": config.get("java", ""),
            "memory": config.get("memory", ""),
            "rendering": config.get("rendering", ""),
            "auto_xhost": config.get("auto_xhost", True),
            "tray": normalize_tray(config.get("tray", False)),
            "host_filter": normalize_host_filter(config.get("host_filter")),
            "blocked_hosts": config.get("blocked_hosts") or {},
            "allowed_hosts": config.get("allowed_hosts") or {},
        }

        with open(CONFIG_FILE, "w") as f:
            yaml.dump(save_data, f, default_flow_style=False)

        return True
    except Exception as e:
        print(f"Error: Could not save config file: {e}")
        return False


def merge_config(detected: dict[str, str], saved: dict[str, Any]) -> dict[str, Any]:
    """
    Merge detected and saved configurations.
    Saved config overrides detection for non-empty values.

    Args:
        detected: Auto-detected configuration
        saved: User-saved configuration

    Returns:
        dict: Merged configuration
    """
    merged: dict[str, Any] = dict(detected)

    # Override with saved config if value is not empty
    for key in ["runtime", "gpu", "display", "audio"]:
        saved_value = saved.get(key, "")
        if isinstance(saved_value, (int, float)):
            saved_value = str(saved_value)
        if isinstance(saved_value, str) and saved_value.strip():
            merged[key] = saved_value

    # Java isn't detected; it comes from the saved config or the default.
    merged["java"] = normalize_java(saved.get("java"))
    merged["memory"] = normalize_memory(saved.get("memory"))
    merged["rendering"] = normalize_rendering(saved.get("rendering"))

    # Add auto_xhost setting
    merged["auto_xhost"] = saved.get("auto_xhost", True)
    merged["tray"] = normalize_tray(saved.get("tray", False))

    merged["host_filter"] = normalize_host_filter(saved.get("host_filter"))
    merged["blocked_hosts"] = normalize_hosts(saved.get("blocked_hosts"), BLOCK_PRESETS)
    merged["allowed_hosts"] = normalize_hosts(saved.get("allowed_hosts"), ALLOW_PRESETS)

    return merged


def get_config_path() -> Path:
    """
    Get the configuration file path.

    Returns:
        Path: Path to config file
    """
    return CONFIG_FILE


def config_exists() -> bool:
    """
    Check if configuration file exists.

    Returns:
        bool: True if config file exists
    """
    return CONFIG_FILE.exists()


def reset_config() -> bool:
    """
    Delete the configuration file.

    Returns:
        bool: True if successful or file didn't exist
    """
    try:
        if CONFIG_FILE.exists():
            CONFIG_FILE.unlink()
        return True
    except Exception as e:
        print(f"Error: Could not delete config file: {e}")
        return False


def create_default_config() -> dict[str, Any]:
    """
    Create a default configuration template.

    Returns:
        dict: Default configuration
    """
    return {
        "runtime": "",  # Empty means auto-detect
        "gpu": "",
        "display": "",
        "audio": "",
        "java": "",  # Empty means the default (DEFAULT_JAVA)
        "memory": "",  # Empty means the default (DEFAULT_MEMORY)
        "rendering": "",  # Empty means the default (DEFAULT_RENDERING)
        "auto_xhost": True,
        "tray": False,  # Tray icon; closing the window then hides it to the tray
        "host_filter": DEFAULT_HOST_FILTER,
        "blocked_hosts": {},  # host: true/false, on top of BLOCK_PRESETS
        "allowed_hosts": {},  # host: true/false, on top of ALLOW_PRESETS
    }


def default_config_text() -> str:
    """Commented template written when the user opens a config that doesn't exist yet."""
    return (
        "# Craftainer configuration\n"
        "# Leave a value empty for auto-detection / the default.\n"
        "\n"
        "runtime: ''   # podman | docker\n"
        "gpu: ''       # nvidia | amd | intel\n"
        "display: ''   # x11 | wayland | wslg\n"
        "audio: ''     # pulseaudio | none\n"
        f"java: ''      # {' | '.join(JAVA_VERSIONS)} (default {DEFAULT_JAVA})\n"
        f"memory: ''    # container cap: {' | '.join(MEMORY_LIMITS)} (default {DEFAULT_MEMORY})\n"
        f"rendering: '' # Windows/WSL only: {' | '.join(RENDERING_MODES)} "
        f"(default {DEFAULT_RENDERING})\n"
        "auto_xhost: true\n"
        "tray: false   # tray icon; closing the window hides it there (needs pystray)\n"
        "\n"
        "# Which hosts TLauncher and the game can reach (subdomains included).\n"
        f"host_filter: {DEFAULT_HOST_FILTER}  # {' | '.join(HOST_FILTER_MODES)} (only the ticked hosts)\n"
        "blocked_hosts: {}  # e.g. {example.com: true, stat.fastrepo.org: false}\n"
        "allowed_hosts: {}  # used by 'allow'; add your Minecraft server here\n"
    )

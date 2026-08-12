from __future__ import annotations


def human_size(num_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < 1024 or unit == "TB":
            return f"{num_bytes:.0f} {unit}" if unit == "B" else f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f} TB"


def device_type_icon_name(device_type: str) -> str:
    return {
        "mobile": "phone-symbolic",
        "desktop": "computer-symbolic",
        "web": "globe-symbolic",
        "headless": "utilities-terminal-symbolic",
        "server": "network-server-symbolic",
    }.get(device_type, "computer-symbolic")

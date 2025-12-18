import json
from pathlib import Path
from typing import Tuple, Dict, Any

ALLOWED_TYPES = {"cli"}

def _is_semver_like(v: str) -> bool:
    # Minimal check: "x.y.z" numeric
    parts = v.split(".")
    if len(parts) != 3:
        return False
    return all(p.isdigit() for p in parts)

def ver_key(v: str):
    # "1.2.10" sorts after "1.2.2"
    try:
        return tuple(int(x) for x in v.split("."))
    except Exception:
        return (-1, -1, -1)

def load_game_config(game_dir: Path) -> Tuple[bool, Dict[str, Any] | str]:
    cfg_path = game_dir / "config.json"
    if not cfg_path.exists():
        return False, "config.json missing"
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception as e:
        return False, f"config.json invalid JSON: {e}"
    if not isinstance(cfg, dict):
        return False, "config.json must be a JSON object"
    return True, cfg

def validate_game_package(game_dir: Path, enforce_hw2: bool = True) -> Tuple[bool, str]:
    ok, cfg_or_err = load_game_config(game_dir)
    if not ok:
        return False, str(cfg_or_err)
    cfg = cfg_or_err  # type: ignore

    # required fields
    for k in ("name", "version", "max_players", "type", "entry"):
        if k not in cfg:
            return False, f"config.json missing required field: {k}"

    name = cfg.get("name")
    version = cfg.get("version")
    max_players = cfg.get("max_players")
    gtype = cfg.get("type")
    entry = cfg.get("entry")

    if not isinstance(name, str) or not name.strip():
        return False, "config.json: name must be a non-empty string"
    if not isinstance(version, str) or not version.strip():
        return False, "config.json: version must be a non-empty string"
    if not _is_semver_like(version):
        return False, "config.json: version must look like x.y.z (e.g., 1.0.1)"
    if not isinstance(max_players, int):
        return False, "config.json: max_players must be an integer"
    if enforce_hw2 and max_players < 2:
        return False, "HW requirement: max_players must be more than 2"
    if not isinstance(gtype, str) or gtype not in ALLOWED_TYPES:
        return False, f"config.json: type must be one of {sorted(ALLOWED_TYPES)}"

    if not isinstance(entry, dict):
        return False, "config.json: entry must be an object"
    if "server" not in entry or "client" not in entry:
        return False, "config.json: entry must include {server, client}"

    server_entry = entry.get("server")
    client_entry = entry.get("client")
    if not isinstance(server_entry, str) or not server_entry.strip():
        return False, "config.json: entry.server must be a non-empty string"
    if not isinstance(client_entry, str) or not client_entry.strip():
        return False, "config.json: entry.client must be a non-empty string"

    # ensure files exist in the package directory
    if not (game_dir / server_entry).exists():
        return False, f"Missing entry.server file: {server_entry}"
    if not (game_dir / client_entry).exists():
        return False, f"Missing entry.client file: {client_entry}"

    return True, "ok"

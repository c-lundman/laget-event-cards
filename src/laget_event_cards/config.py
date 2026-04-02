from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


DEFAULT_CONFIG_PATH = Path.home() / ".config" / "laget-event-cards" / "config.json"


@dataclass
class AppConfig:
    email: str | None = None
    password: str | None = None
    home_address: str | None = None
    resrobot_api_key: str | None = None
    output_dir: Path | None = None
    state_path: Path | None = None


def load_config(path: Path) -> AppConfig:
    if not path.exists():
        return AppConfig()

    payload = json.loads(path.read_text(encoding="utf-8"))
    credentials = payload.get("credentials", {})
    defaults = payload.get("defaults", {})
    return AppConfig(
        email=credentials.get("email"),
        password=credentials.get("password"),
        resrobot_api_key=credentials.get("resrobot_api_key"),
        home_address=defaults.get("home_address"),
        output_dir=Path(defaults["output_dir"]) if defaults.get("output_dir") else None,
        state_path=Path(defaults["state_path"]) if defaults.get("state_path") else None,
    )


def write_config(path: Path, config: AppConfig) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "credentials": {
            "email": config.email,
            "password": config.password,
            "resrobot_api_key": config.resrobot_api_key,
        },
        "defaults": {
            "home_address": config.home_address,
            "output_dir": str(config.output_dir) if config.output_dir else None,
            "state_path": str(config.state_path) if config.state_path else None,
        },
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

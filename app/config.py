"""Einstellungen aus Umgebungsvariablen."""
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from app.errors import CodedError


class ConfigError(CodedError):
    pass


@dataclass(frozen=True)
class Settings:
    immich_url: str
    immich_api_key: str
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    data_dir: Path


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    def need(name: str) -> str:
        value = (env.get(name) or "").strip()
        if not value:
            raise ConfigError(f"Umgebungsvariable {name} fehlt", "config_missing", {"name": name})
        return value

    port = (env.get("DB_PORT") or "5432").strip()
    if not port.isdigit():
        raise ConfigError("Umgebungsvariable DB_PORT muss eine Zahl sein", "config_invalid", {"name": "DB_PORT"})
    return Settings(
        immich_url=need("IMMICH_URL").rstrip("/"),
        immich_api_key=need("IMMICH_API_KEY"),
        db_host=need("DB_HOST"),
        db_port=int(port),
        db_name=(env.get("DB_NAME") or "immich").strip(),
        db_user=need("DB_USER"),
        db_password=need("DB_PASSWORD"),
        data_dir=Path((env.get("DATA_DIR") or "/data").strip()),
    )

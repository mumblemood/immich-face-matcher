import pytest

from app.config import ConfigError, load_settings


def test_load_settings_strips_slash_and_defaults():
    s = load_settings({"IMMICH_URL": "http://x:2283/", "IMMICH_API_KEY": "k",
                       "DB_HOST": "db", "DB_USER": "u", "DB_PASSWORD": "p"})
    assert s.immich_url == "http://x:2283" and s.db_port == 5432
    assert s.db_name == "immich" and str(s.data_dir) == "/data"


def test_missing_variable_names_it():
    with pytest.raises(ConfigError, match="IMMICH_API_KEY"):
        load_settings({"IMMICH_URL": "http://x"})

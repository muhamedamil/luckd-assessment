"""Settings refuse a malformed database URL without revealing it."""

import pytest

from backend.settings import SettingsError, load_settings

SECRET = "s3cr(e)t%q"


def test_a_malformed_database_url_is_rejected_without_echoing_it() -> None:
    url = f"postgresql://postgres.ref:{SECRET}@pooler.example.com:5432/postgres"

    with pytest.raises(SettingsError) as raised:
        load_settings(database_url=url)

    message = str(raised.value)
    assert "percent-encode" in message
    assert SECRET not in message
    assert "%q" not in message
    # Nothing chained either, so a traceback cannot show the original error.
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__


def test_a_well_formed_database_url_is_accepted() -> None:
    url = "postgresql://postgres.ref:s3cr%28e%29t%25q@pooler.example.com:5432/postgres"

    assert load_settings(database_url=url).database_url == url

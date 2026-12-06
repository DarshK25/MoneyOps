from app.config import filter_cors_origins, parse_cors_origins


def test_parse_cors_origins_strips_blanks():
    assert parse_cors_origins(
        " https://app.moneyops.in , , https://admin.moneyops.in "
    ) == ["https://app.moneyops.in", "https://admin.moneyops.in"]


def test_parse_cors_origins_allows_empty_list():
    assert parse_cors_origins("") == []


def test_production_drops_loopback_origins():
    origins = ["http://localhost:3000", "https://app.moneyops.in", "http://127.0.0.1:5173"]

    assert filter_cors_origins(origins, "production") == ["https://app.moneyops.in"]
    assert filter_cors_origins(origins, "development") == origins


def test_parse_cors_origins_rejects_credentialed_wildcard():
    try:
        parse_cors_origins("https://app.moneyops.in,*")
    except ValueError as exc:
        assert "cannot contain '*'" in str(exc)
    else:
        raise AssertionError("wildcard origin should be rejected")

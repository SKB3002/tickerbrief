"""Unit tests for app.services.ticker.resolver_service.

Covers:
  - _detect_market() for US, Indian, and UK ticker suffixes.
  - configs/ticker_aliases.yaml structural integrity.
"""


def test_detect_market_us_nvda() -> None:
    from app.services.data_sources.base import Market
    from app.services.ticker.resolver_service import _detect_market

    assert _detect_market("NVDA") == Market.US


def test_detect_market_us_aapl() -> None:
    from app.services.data_sources.base import Market
    from app.services.ticker.resolver_service import _detect_market

    assert _detect_market("AAPL") == Market.US


def test_detect_market_india_ns_suffix() -> None:
    from app.services.data_sources.base import Market
    from app.services.ticker.resolver_service import _detect_market

    assert _detect_market("RELIANCE.NS") == Market.IN


def test_detect_market_india_bo_suffix() -> None:
    from app.services.data_sources.base import Market
    from app.services.ticker.resolver_service import _detect_market

    assert _detect_market("TCS.BO") == Market.IN


def test_detect_market_uk_ulvr() -> None:
    from app.services.data_sources.base import Market
    from app.services.ticker.resolver_service import _detect_market

    assert _detect_market("ULVR.L") == Market.UK


def test_detect_market_uk_hsba() -> None:
    from app.services.data_sources.base import Market
    from app.services.ticker.resolver_service import _detect_market

    assert _detect_market("HSBA.L") == Market.UK


def test_ticker_aliases_yaml_loads() -> None:
    import pathlib

    import yaml

    path = pathlib.Path("configs/ticker_aliases.yaml")
    data = yaml.safe_load(path.read_text())
    assert "aliases" in data
    assert len(data["aliases"]) >= 10

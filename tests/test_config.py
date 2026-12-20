from app.config import DEFAULT_RATES_TO_EUR, load_config


def test_partial_rates_override_keeps_defaults(tmp_path):
    config_path = tmp_path / "config.yaml"
    config_path.write_text("currency:\n  rates_to_eur:\n    usd: 0.95\n", encoding="utf-8")
    config = load_config(config_path=config_path, data_dir=tmp_path)
    assert config.rates_to_eur["USD"] == 0.95
    assert config.rates_to_eur["EUR"] == 1.0
    assert config.rates_to_eur["RUB"] == DEFAULT_RATES_TO_EUR["RUB"]
    assert config.rates_to_eur["GBP"] == DEFAULT_RATES_TO_EUR["GBP"]


def test_missing_rates_fall_back_to_defaults(tmp_path):
    config = load_config(config_path=tmp_path / "missing.yaml", data_dir=tmp_path)
    assert config.rates_to_eur == DEFAULT_RATES_TO_EUR

from sn123_mantis_miner.mantis_public import config


def test_expected_challenges_present():
    tickers = [c["ticker"] for c in config.CHALLENGES]
    assert tickers == [
        "ETH",
        "ETHHITFIRST",
        "ETHLBFGS",
        "BTCLBFGS",
        "CADUSD",
        "NZDUSD",
        "CHFUSD",
        "XAGUSD",
        "MULTIBREAKOUT",
        "MULTIXSEC",
        "FUNDINGXSEC",
        "TRADEMIX",
    ]


def test_asset_sets_have_expected_sizes():
    assert len(config.BREAKOUT_ASSETS) == 33
    assert len(config.FUNDING_ASSETS) == 20
    assert config.TRADE_MIX_ASSETS == ["BTC", "ETH", "TAO", "SOL"]


def test_trade_mix_weight_targets_15_percent_before_burn():
    total = sum(c["weight"] for c in config.CHALLENGES)
    trade = config.CHALLENGE_MAP["TRADEMIX"]["weight"]
    assert abs(trade / total - 0.15) < 1e-12

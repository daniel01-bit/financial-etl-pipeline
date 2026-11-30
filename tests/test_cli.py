from main import DEFAULT_TICKERS, parse_args


def test_parse_arge_defaults():

    args = parse_args([])

    assert args.tickers == DEFAULT_TICKERS
    assert args.period == "1mo"

def test_parse_args_custom_values():

    args = parse_args(["--tickers", "AAPL", "MSFT", "--period", "5d"])

    assert args.tickers == ["AAPL", "MSFT"]
    assert args.period == "5d"
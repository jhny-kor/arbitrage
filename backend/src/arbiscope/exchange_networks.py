from arbiscope.exchange_adapter_utils import (
    AssetNetwork,
    JsonMap,
    NetworkParser,
    as_bool,
    as_list,
    as_map,
    as_str,
    network,
)


def upbit_networks(raw: JsonMap) -> list[AssetNetwork]:
    return [
        network(
            exchange="upbit",
            asset=as_str(item["currency"]),
            network_name=as_str(item["net_type"]),
            enabled=as_bool(item["withdraw_enabled"]) and as_bool(item["deposit_enabled"]),
            fee=as_str(item["withdraw_fee"]),
            minimum=as_str(item["withdraw_min"]),
        )
        for item in [as_map(value) for value in as_list(raw["networks"])]
    ]


def binance_networks(raw: JsonMap) -> list[AssetNetwork]:
    coin = as_map(as_list(raw["coins"])[0])
    return [
        network(
            exchange="binance",
            asset=as_str(coin["coin"]),
            network_name=as_str(item["network"]),
            enabled=as_bool(item["depositEnable"]) and as_bool(item["withdrawEnable"]),
            fee=as_str(item["withdrawFee"]),
            minimum=as_str(item["withdrawMin"]),
        )
        for item in [as_map(value) for value in as_list(coin["networkList"])]
    ]


def okx_networks(raw: JsonMap) -> list[AssetNetwork]:
    return [
        network(
            exchange="okx",
            asset=as_str(item["ccy"]),
            network_name=as_str(item["chain"]),
            enabled=as_bool(item["canDep"]) and as_bool(item["canWd"]),
            fee=as_str(item["minFee"]),
            minimum=as_str(item["minWd"]),
        )
        for item in [as_map(value) for value in as_list(raw["data"])]
    ]


def bybit_networks(raw: JsonMap) -> list[AssetNetwork]:
    asset = as_map(as_list(as_map(raw["result"])["coin"])[0])
    return [
        network(
            exchange="bybit",
            asset=as_str(asset["coin"]),
            network_name=as_str(item["chain"]),
            enabled=(
                as_str(item["chainDeposit"]) == "1" and as_str(item["chainWithdraw"]) == "1"
            ),
            fee=as_str(item["withdrawFee"]),
            minimum=as_str(item["withdrawMin"]),
        )
        for item in [as_map(value) for value in as_list(asset["chains"])]
    ]


NETWORK_PARSERS: dict[str, NetworkParser] = {
    "upbit": upbit_networks,
    "binance": binance_networks,
    "okx": okx_networks,
    "bybit": bybit_networks,
}

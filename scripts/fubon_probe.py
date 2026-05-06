#!/usr/bin/env python3
from __future__ import annotations

import argparse
import platform
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
WORKER_DIR = ROOT / "backend" / "worker"
sys.path.insert(0, str(WORKER_DIR))

from fubon_adapter import (  # noqa: E402
    FubonConfig,
    create_sdk,
    extract_login_summary,
    init_realtime,
    login_sdk,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Probe Fubon Neo login, REST candles, and websocket subscriptions."
    )
    parser.add_argument(
        "--symbols",
        nargs="+",
        default=["TXFR1", "MXFR1"],
        help="Symbols to probe.",
    )
    parser.add_argument(
        "--seconds",
        type=float,
        default=10.0,
        help="Seconds to keep websocket subscriptions open.",
    )
    parser.add_argument(
        "--no-websocket",
        action="store_true",
        help="Skip websocket subscribe probe.",
    )
    args = parser.parse_args()

    config = FubonConfig.from_env()

    print(f"python={platform.python_version()} machine={platform.machine()}")
    print(f"login_method={config.login_method}")
    print(f"fubon_id={_mask(config.customer_id)}")
    print(f"cert_path={config.cert_path}")
    print(f"cert_exists={config.has_cert_file}")
    print(f"login_required={config.login_required}")

    try:
        sdk = create_sdk()
        print("sdk_import=ok")
    except Exception as exc:
        print(f"sdk_import=failed {type(exc).__name__}: {exc}")
        return 2

    try:
        login_result = login_sdk(sdk, config)
        summary = extract_login_summary(login_result)
        print(f"login_is_success={summary.is_success}")
        print(f"login_message={summary.message}")
        print(f"login_account_count={summary.account_count}")
        for index, account in enumerate(summary.accounts, start=1):
            print(
                "login_account_{} type={} branch={} account={}".format(
                    index,
                    account.account_type or "-",
                    account.branch_no or "-",
                    _mask(account.account),
                )
            )
    except Exception as exc:
        print(f"login=failed {type(exc).__name__}: {exc}")
        return 3

    try:
        init_realtime(sdk)
        print("init_realtime=ok")
    except Exception as exc:
        print(f"init_realtime=failed {type(exc).__name__}: {exc}")
        return 4

    _probe_rest_candles(sdk, args.symbols)

    if not args.no_websocket:
        _probe_websocket(sdk, args.symbols, args.seconds)

    return 0


def _probe_rest_candles(sdk: Any, symbols: list[str]) -> None:
    try:
        restfutopt = sdk.marketdata.rest_client.futopt
    except Exception as exc:
        print(f"rest_client=failed {type(exc).__name__}: {exc}")
        return

    for symbol in symbols:
        try:
            result = restfutopt.intraday.candles(symbol=symbol, resolution="1")
            data = getattr(result, "data", result)
            rows = data if isinstance(data, list) else list(data or [])
            print(f"rest_candles {symbol}=ok count={len(rows)}")
            if rows:
                print(f"rest_candles {symbol} first_keys={sorted(rows[0].keys())}")
        except Exception as exc:
            print(f"rest_candles {symbol}=failed {type(exc).__name__}: {_one_line(exc)}")


def _probe_websocket(sdk: Any, symbols: list[str], seconds: float) -> None:
    try:
        futopt_ws = sdk.marketdata.websocket_client.futopt
    except Exception as exc:
        print(f"websocket_client=failed {type(exc).__name__}: {exc}")
        return

    message_count = 0

    def on_message(message: Any) -> None:
        nonlocal message_count
        message_count += 1
        print(f"websocket_message #{message_count}: {_one_line(message)[:500]}")

    try:
        futopt_ws.on("message", on_message)
        futopt_ws.connect()
        print("websocket_connect=ok")

        for symbol in symbols:
            futopt_ws.subscribe({"channel": "trades", "symbol": symbol})
            print(f"websocket_subscribe {symbol}=sent")

        time.sleep(max(seconds, 0))
        print(f"websocket_messages={message_count}")
    except Exception as exc:
        print(f"websocket=failed {type(exc).__name__}: {_one_line(exc)}")
    finally:
        try:
            futopt_ws.disconnect()
        except Exception:
            pass


def _one_line(value: object) -> str:
    return " ".join(str(value).split())


def _mask(value: object) -> str:
    text = str(value or "")
    if not text:
        return "-"
    if len(text) <= 4:
        return "*" * len(text)
    return f"{text[:2]}{'*' * (len(text) - 4)}{text[-2:]}"


if __name__ == "__main__":
    raise SystemExit(main())

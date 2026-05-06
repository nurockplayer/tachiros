from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

try:
    from fubon_neo.sdk import FubonSDK, Mode
except ImportError:
    FubonSDK = None
    Mode = None


TRUE_VALUES = {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class FubonConfig:
    customer_id: str | None
    password: str | None
    secret_key: str | None
    cert_path: str
    cert_pass: str | None
    login_required: bool

    @classmethod
    def from_env(cls) -> "FubonConfig":
        return cls(
            customer_id=os.getenv("FUBON_ID"),
            password=os.getenv("FUBON_PASSWORD"),
            secret_key=os.getenv("FUBON_SECRET_KEY"),
            cert_path=os.getenv("FUBON_CERT_PATH", "/certs/fubon.pfx"),
            cert_pass=os.getenv("FUBON_CERT_PASS"),
            login_required=os.getenv("FUBON_LOGIN_REQUIRED", "").lower()
            in TRUE_VALUES,
        )

    @property
    def has_login_material(self) -> bool:
        return bool(
            self.customer_id
            and self.cert_path
            and (self.secret_key or self.password)
        )

    @property
    def has_cert_file(self) -> bool:
        return os.path.exists(self.cert_path)

    @property
    def cert_password(self) -> str:
        return self.cert_pass or self.customer_id or ""

    @property
    def login_method(self) -> str:
        return "apikey" if self.secret_key else "password"


@dataclass(frozen=True)
class AccountSummary:
    account_type: str
    branch_no: str
    account: str


@dataclass(frozen=True)
class LoginSummary:
    is_success: bool | None
    message: str | None
    accounts: list[AccountSummary]

    @property
    def account_count(self) -> int:
        return len(self.accounts)


def has_fubon_credentials(config: FubonConfig | None = None) -> bool:
    config = config or FubonConfig.from_env()
    return config.has_login_material and config.has_cert_file


def is_sdk_available() -> bool:
    return FubonSDK is not None and Mode is not None


def create_sdk() -> Any:
    if FubonSDK is None:
        raise RuntimeError(
            "fubon_neo SDK is not available. Mount/install the official wheel first."
        )
    return FubonSDK()


def login_sdk(sdk: Any, config: FubonConfig) -> Any:
    if not config.customer_id:
        raise RuntimeError("FUBON_ID is required for Fubon login.")
    if not config.cert_path:
        raise RuntimeError("FUBON_CERT_PATH is required for Fubon login.")

    if config.secret_key:
        return sdk.apikey_login(
            config.customer_id,
            config.secret_key,
            config.cert_path,
            config.cert_password,
        )

    if config.password:
        return sdk.login(
            config.customer_id,
            config.password,
            config.cert_path,
            config.cert_password,
        )

    raise RuntimeError("FUBON_SECRET_KEY or FUBON_PASSWORD is required for Fubon login.")


def init_realtime(sdk: Any) -> None:
    if Mode is None:
        raise RuntimeError("fubon_neo Mode is not available.")
    sdk.init_realtime(Mode.Speed)


def extract_login_summary(result: Any) -> LoginSummary:
    accounts = [
        AccountSummary(
            account_type=str(
                getattr(account, "account_type", getattr(account, "accountType", ""))
                or ""
            ),
            branch_no=str(
                getattr(account, "branch_no", getattr(account, "branchNo", ""))
                or ""
            ),
            account=str(getattr(account, "account", "") or ""),
        )
        for account in _as_account_list(getattr(result, "data", None))
    ]

    return LoginSummary(
        is_success=getattr(result, "is_success", getattr(result, "isSuccess", None)),
        message=getattr(result, "message", None),
        accounts=accounts,
    )


def log_login_result(
    result: Any,
    logger: logging.Logger,
    *,
    login_required: bool = False,
) -> LoginSummary:
    summary = extract_login_summary(result)

    if summary.is_success is False:
        message = summary.message or "unknown error"
        if login_required:
            raise RuntimeError(f"Fubon login failed: {message}")
        logger.warning("富邦登入回傳非成功：%s；仍嘗試初始化行情模式", message)
        return summary

    if summary.is_success is True:
        logger.info("富邦登入成功，取得 %d 個帳號", summary.account_count)
    else:
        logger.info("富邦登入結果未標示成功狀態，取得 %d 個帳號", summary.account_count)

    for index, account in enumerate(summary.accounts, start=1):
        logger.info(
            "富邦帳號 #%d: type=%s branch=%s account=%s",
            index,
            account.account_type or "-",
            account.branch_no or "-",
            _mask_account(account.account),
        )

    return summary


def _as_account_list(data: Any) -> list[Any]:
    if data is None:
        return []
    if isinstance(data, list):
        return data
    if isinstance(data, tuple):
        return list(data)
    return [data]


def _mask_account(value: object) -> str:
    text = str(value or "")
    if not text:
        return "-"
    if len(text) <= 2:
        return "**"
    return f"{'*' * (len(text) - 2)}{text[-2:]}"

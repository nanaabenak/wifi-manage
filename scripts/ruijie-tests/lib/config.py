"""Load lab configuration from environment / .env (never commit secrets)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"


@dataclass(frozen=True)
class Config:
    cloud_url: str
    appid: str
    secret: str
    group_id: str
    user_group_id: str
    profile_id: str
    tenant_id: str
    test_sn: str
    test_prefix: str
    allow_mutations: bool
    allow_delete: bool

    @property
    def auth_ready(self) -> bool:
        return bool(self.cloud_url and self.appid and self.secret)

    @property
    def voucher_ready(self) -> bool:
        return self.auth_ready and bool(
            self.group_id and self.user_group_id and self.profile_id
        )

    @property
    def account_ready(self) -> bool:
        return self.voucher_ready

    @property
    def client_ready(self) -> bool:
        return self.auth_ready and bool(self.group_id)

    @property
    def traffic_device_ready(self) -> bool:
        return self.client_ready and bool(self.test_sn)


def load_config() -> Config:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH)
    load_dotenv()  # also allow process environment

    def g(name: str, default: str = "") -> str:
        return (os.environ.get(name) or default).strip()

    def flag(name: str) -> bool:
        return g(name, "0") in {"1", "true", "TRUE", "yes", "YES"}

    return Config(
        cloud_url=g("RUIJIE_CLOUD_URL", "https://cloud-as.ruijienetworks.com").rstrip(
            "/"
        ),
        appid=g("RUIJIE_APPID"),
        secret=g("RUIJIE_SECRET"),
        group_id=g("RUIJIE_GROUP_ID"),
        user_group_id=g("RUIJIE_USER_GROUP_ID"),
        profile_id=g("RUIJIE_PROFILE_ID"),
        tenant_id=g("RUIJIE_TENANT_ID"),
        test_sn=g("RUIJIE_TEST_SN"),
        test_prefix=g("RUIJIE_TEST_PREFIX", "nmtest"),
        allow_mutations=flag("RUIJIE_ALLOW_MUTATIONS"),
        allow_delete=flag("RUIJIE_ALLOW_DELETE"),
    )

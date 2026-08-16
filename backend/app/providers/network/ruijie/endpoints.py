"""Documented Ruijie Cloud endpoints.

Every constant below is transcribed from Ruijie Cloud API Reference Manual
V2.0.3 as catalogued in `docs/v1.5/RUIJIE_API_NOTES.md`. Nothing may be added
here that is not in that manual — inventing endpoints is forbidden by
`AGENT_RULES.md` and by the capability matrix.
"""

from __future__ import annotations

# §2.1.1 — the manual states this query token is fixed ("no need change this value").
OAUTH_FIXED_TOKEN = "d63dss0a81e4415a889ac5b78fsc904a"

# --- Authentication (§2.1) ---
ACCESS_TOKEN = "/service/api/oauth20/client/access_token"
TOKEN_REFRESH = "/service/api/token/refresh"
ORG_ACCOUNT_INFO = "/service/api/org/account/info"

# --- Network groups (§2.2.1) ---
GROUP_TREE = "/service/api/group/single/tree"

# --- User groups / packages (§2.7.1) ---
def user_group_list(group_id: str) -> str:
    return f"/service/api/intl/usergroup/list/{group_id}"


# --- Vouchers (§2.3) ---
def voucher_create(group_id: str) -> str:
    """§2.3.1 Generate Voucher — Ruijie-generated codes."""
    return f"/service/api/open/auth/voucher/create/{group_id}"


def voucher_customer_create(group_id: str, code: str) -> str:
    """§2.3.2 Receive Customized Voucher — caller-supplied code."""
    return f"/service/api/open/auth/voucher/customerCreate/{group_id}/{code}"


def voucher_get_list(group_id: str) -> str:
    """§2.3.3 Query Voucher List."""
    return f"/service/api/open/auth/voucher/getList/{group_id}"


# --- Fixed accounts (§2.4) ---
def account_create(group_id: str) -> str:
    """§2.4.1 Add Account (typed URL; the manual's curl shows a legacy path)."""
    return f"/service/api/open/auth/account/create/{group_id}"


def account_delete(group_id: str) -> str:
    """§2.4.2 Delete Account."""
    return f"/service/api/open/auth/account/delete/{group_id}"


def account_get_list(group_id: str) -> str:
    """§2.4.3 Query Account List."""
    return f"/service/api/open/auth/account/getList/{group_id}"


def account_update(group_id: str) -> str:
    """§2.4.4 Update Account Information."""
    return f"/service/api/open/auth/account/update/{group_id}"


def account_status_summary(group_id: str) -> str:
    """§2.4.6 Get All Account Information (counters)."""
    return f"/service/api/open/auth/account/getStatusSummary/{group_id}"


# --- Clients (§2.5.1, §3.0) ---
STA_USERS = "/logbizagent/logbiz/api/sta/sta_users"
CURRENT_USER = "/service/api/open/v1/dev/user/current-user"

# --- Traffic (§2.6.2) ---
FLOW_SHOW_HOUR = "/logbizagent/logbiz/api/flow/show/hour"

# §2.5.1 staType values
STA_TYPE_CURRENT = "currentUser"
STA_TYPE_HISTORY = "onofflineUserHistory"

# Documented paging caps
VOUCHER_PAGE_SIZE_MAX = 200  # §2.3.3 pageSize 1–200
VOUCHER_QUANTITY_MAX = 500  # §2.3.1 quantity ≤ 500

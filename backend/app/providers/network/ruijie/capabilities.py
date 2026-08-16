"""Capabilities NetManager needs that Ruijie Open API V2.0.3 does not document.

These are refused in code — no endpoint is guessed, no HTTP is sent. Each entry
points at the blocker that must be cleared (vendor clarification or lab proof)
before the capability can exist at all.

Source: `docs/v1.5/RUIJIE_API_NOTES.md` §7 and §15,
`docs/v1.5/RUIJIE_CAPABILITY_MATRIX.md` BLOCKERS 7, 8, 11.
"""

from __future__ import annotations

from app.providers.network.ruijie.errors import RuijieCapabilityNotDocumented

UNDOCUMENTED_CAPABILITIES: dict[str, str] = {
    "client_kick": (
        "No kick/force-logout/disconnect REST endpoint exists in API Reference "
        "Manual V2.0.3; Cloud UI 'Client Disconnect' is not an open API. "
        "Blocker 8 in RUIJIE_CAPABILITY_MATRIX.md."
    ),
    "voucher_delete": (
        "No delete-voucher endpoint is documented. Blocker 7 in "
        "RUIJIE_CAPABILITY_MATRIX.md."
    ),
    "voucher_disable": (
        "No disable/suspend-voucher endpoint is documented; validity is owned by "
        "the User Group package (quota/period). Blocker 7."
    ),
    "account_disable": (
        "No disable/suspend-account endpoint is documented. The `disableStatus` "
        "field appears in examples with no definition. Delete is the only "
        "documented hard deprovision (§2.4.2)."
    ),
    "package_create": (
        "Creating or editing User Group packages (quota, period, concurrent "
        "devices) is Cloud UI only; no open API. Blocker 3."
    ),
    "voucher_quota_update": (
        "Quota/expiry cannot be changed on an existing voucher; they belong to "
        "the package. No documented endpoint."
    ),
    "account_reset": (
        "§2.4.5 exists but its semantics (usage wipe? bindings? password?) are "
        "undefined. Matrix marks it UNKNOWN — not safe to call."
    ),
    "mac_unbind": (
        "Bind/unbind MAC is a Cloud UI action; no open API documented."
    ),
    "blocklist": (
        "Client blocklist/allowlist is a UI/config feature, absent from the open "
        "API manual."
    ),
}


def refuse(capability: str) -> RuijieCapabilityNotDocumented:
    """Build the refusal error for an undocumented capability."""
    blocker = UNDOCUMENTED_CAPABILITIES.get(
        capability, "Not documented in Ruijie Cloud API Reference Manual V2.0.3."
    )
    return RuijieCapabilityNotDocumented(capability, blocker)

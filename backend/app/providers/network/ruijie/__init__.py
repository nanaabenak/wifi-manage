"""Ruijie Cloud provider package.

Layering rule (ARCHITECTURE §4.2): only modules inside this package may build
Ruijie URLs or perform Ruijie HTTP. Services talk to `NetworkAccessProvider`.
"""

from app.providers.network.ruijie.client import RuijieClientConfig, RuijieCloudClient
from app.providers.network.ruijie.errors import (
    RuijieAmbiguousWriteError,
    RuijieAuthError,
    RuijieBusyError,
    RuijieCapabilityNotDocumented,
    RuijieError,
    RuijieMutationsDisabled,
    RuijieNotConfigured,
    RuijieParameterError,
    RuijiePermissionError,
    RuijieProtocolError,
    RuijieServiceError,
    RuijieTimeoutError,
    RuijieTokenExpiredError,
    RuijieTransportError,
)
from app.providers.network.ruijie.provider import RuijieCloudProvider
from app.providers.network.ruijie.tokens import TokenManager
from app.providers.network.ruijie.transport import RuijieTransport, TransportConfig
from app.providers.network.ruijie.voucher_code import (
    format_voucher_code,
    is_documented_format,
)

__all__ = [
    "RuijieClientConfig",
    "RuijieCloudClient",
    "RuijieCloudProvider",
    "RuijieTransport",
    "TransportConfig",
    "TokenManager",
    "RuijieError",
    "RuijieNotConfigured",
    "RuijieMutationsDisabled",
    "RuijieTransportError",
    "RuijieTimeoutError",
    "RuijieProtocolError",
    "RuijieAuthError",
    "RuijieTokenExpiredError",
    "RuijiePermissionError",
    "RuijieParameterError",
    "RuijieBusyError",
    "RuijieServiceError",
    "RuijieAmbiguousWriteError",
    "RuijieCapabilityNotDocumented",
    "format_voucher_code",
    "is_documented_format",
]

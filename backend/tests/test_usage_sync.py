"""Ruijie client and traffic synchronization tests.

The provider is faked at the `NetworkAccessProvider` seam, so these cover
NetManager's half of the problem: mapping MACs to subscriptions, storing raw
samples without duplicates, aggregating usage across devices, and recording job
runs. The V1.00 CSV import path stays the fallback and is asserted intact.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core.config import settings
from app.jobs import base as job_base
from app.jobs.handlers import STA_SYNC_JOB, sta_sync_handler
from app.jobs.scheduler import ScheduledJob, default_jobs, start_scheduler
from app.models.job_run import JobRun
from app.models.subscription import Subscription, SubscriptionCredential
from app.models.subscription_device import SubscriptionDevice
from app.models.traffic import TrafficLog
from app.models.usage import SubscriptionTrafficRecord, UsageSnapshot
from app.providers.network.base import NetworkAccessProvider, ProviderResult
from app.providers.network.ruijie.errors import RuijieTimeoutError, RuijieTransportError
from app.services import usage_sync as sync
from app.services.usage_sync import (
    recompute_usage_from_import,
    resolve_subscription,
    sync_clients_and_traffic,
)

GROUP = "1789"
MAC_A = "AA:BB:CC:DD:EE:01"
MAC_B = "AA:BB:CC:DD:EE:02"
MAC_UNKNOWN = "FF:FF:FF:00:00:09"


# --- fakes ----------------------------------------------------------------


class FakeStaProvider(NetworkAccessProvider):
    """Serves canned STA pages; `error` makes the next call fail."""

    def __init__(self, pages: list[list[dict]] | None = None, error: Exception | None = None):
        self.pages = pages or []
        self.error = error
        self.calls: list[int] = []

    def list_online_clients(
        self, *, group_id, page_index: int = 1, page_size: int = 100, **kwargs
    ) -> ProviderResult:
        self.calls.append(page_index)
        if self.error:
            raise self.error
        rows = self.pages[page_index - 1] if page_index <= len(self.pages) else []
        return ProviderResult(
            ok=True,
            detail=f"{len(rows)} online client(s)",
            raw={"clients": rows, "page_index": page_index, "page_size": page_size},
        )

    def health(self) -> ProviderResult:
        return ProviderResult(ok=True)

    def create_voucher(self, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True)

    def create_fixed_account(self, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True)

    def delete_fixed_account(self, *, account_id, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True)

    def kick_client(self, *, mac, group_id=None, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True)


@pytest.fixture()
def live_sync(monkeypatch):
    monkeypatch.setattr(settings, "RUIJIE_ENABLED", True)
    monkeypatch.setattr(settings, "RUIJIE_LIVE_STA_SYNC", True)
    monkeypatch.setattr(settings, "RUIJIE_GROUP_ID", GROUP)
    monkeypatch.setattr(settings, "RUIJIE_TRAFFIC_UNIT", "mb")
    monkeypatch.setattr(settings, "RUIJIE_SYNC_PAGE_SIZE", 100)


@pytest.fixture()
def provider(monkeypatch):
    holder = {"provider": FakeStaProvider()}
    monkeypatch.setattr(sync, "get_network_provider", lambda _db: holder["provider"])
    return holder


def install(provider_holder, pages=None, error=None) -> FakeStaProvider:
    fake = FakeStaProvider(pages=pages, error=error)
    provider_holder["provider"] = fake
    return fake


# --- fixtures -------------------------------------------------------------


def make_subscription(db, customer, plan, *, status="active", code="abcd-efgh") -> Subscription:
    sub = Subscription(
        customer_id=customer.id,
        plan_id=plan.id,
        service_type=plan.service_type,
        status=status,
        quota_mb=plan.quota_mb,
        used_mb=Decimal("0"),
        max_devices=plan.max_devices,
        provider="ruijie",
        provider_status="active",
        starts_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    sub.sync_remaining()
    db.add(sub)
    db.flush()
    db.add(
        SubscriptionCredential(
            subscription_id=sub.id,
            auth_kind="voucher",
            display_code=code,
            provider_code=code,
            custom_code_status="n/a",
        )
    )
    db.flush()
    return sub


def bind_device(db, subscription, mac: str) -> SubscriptionDevice:
    now = datetime.now(timezone.utc)
    device = SubscriptionDevice(
        subscription_id=subscription.id,
        mac_normalized=sync.normalize_mac(mac),
        mac_display=mac,
        status="offline",
        first_seen_at=now,
        last_seen_at=now,
    )
    db.add(device)
    db.flush()
    return device


def sta_row(
    mac: str,
    *,
    username: str | None = None,
    ip: str = "10.0.0.5",
    session: int | None = 1700000000000,
    up: float | None = 100.0,
    down: float | None = 200.0,
    total: float | None = None,
) -> dict:
    row: dict = {"mac": mac, "userIp": ip, "ssid": "NetManager"}
    if session is not None:
        row["onlineTime"] = session
    if username:
        row["userName"] = username
    if up is not None:
        row["wifiUp"] = up
    if down is not None:
        row["wifiDown"] = down
    if total is not None:
        row["wifiUpDown"] = total
    return row


def records(db, subscription_id=None) -> list[SubscriptionTrafficRecord]:
    query = db.query(SubscriptionTrafficRecord)
    if subscription_id is not None:
        query = query.filter(SubscriptionTrafficRecord.subscription_id == subscription_id)
    return query.all()


# --- MAC mapping ----------------------------------------------------------


def test_new_mac_creates_a_device_on_the_matching_subscription(
    db, customer, voucher_plan, live_sync, provider
):
    sub = make_subscription(db, customer, voucher_plan, code="wxyz-1234")
    install(provider, [[sta_row(MAC_A, username="wxyz-1234")]])

    stats = sync_clients_and_traffic(db)

    assert stats.devices_created == 1
    assert stats.records_processed == 1
    device = db.query(SubscriptionDevice).one()
    assert device.subscription_id == sub.id
    assert device.mac_normalized == "aabbccddee01"
    assert device.mac_display == MAC_A
    assert device.ip_address == "10.0.0.5"
    assert device.status == "online"


def test_existing_mac_updates_rather_than_duplicates(
    db, customer, voucher_plan, live_sync, provider
):
    sub = make_subscription(db, customer, voucher_plan)
    existing = bind_device(db, sub, MAC_A)
    install(provider, [[sta_row(MAC_A, ip="10.0.0.77")]])

    stats = sync_clients_and_traffic(db)

    assert stats.devices_created == 0
    assert stats.devices_updated == 1
    assert db.query(SubscriptionDevice).count() == 1
    db.refresh(existing)
    assert existing.ip_address == "10.0.0.77"
    assert existing.status == "online"


def test_portal_identity_maps_traffic_to_the_subscription(
    db, customer, voucher_plan, live_sync, provider
):
    """The credential Ruijie echoes back is what links MAC traffic to an account."""
    sub = make_subscription(db, customer, voucher_plan, code="link-0001")

    resolution = resolve_subscription(
        db, mac_normalized="aabbccddee01", username="LINK-0001"
    )
    assert resolution.subscription is not None
    assert resolution.subscription.id == sub.id
    assert resolution.matched_by == "credential"

    install(provider, [[sta_row(MAC_A, username="link-0001")]])
    sync_clients_and_traffic(db)
    assert records(db, sub.id)[0].mac_normalized == "aabbccddee01"


def test_known_mac_maps_to_the_customers_current_subscription(
    db, customer, voucher_plan, live_sync, provider
):
    """A renewed customer keeps the same laptop; usage follows the new subscription."""
    old = make_subscription(db, customer, voucher_plan, status="expired", code="old-0001")
    bind_device(db, old, MAC_A)
    current = make_subscription(db, customer, voucher_plan, code="new-0001")

    install(provider, [[sta_row(MAC_A)]])
    sync_clients_and_traffic(db)

    assert records(db, current.id)
    assert not records(db, old.id)


def test_unknown_mac_is_stored_unattributed(db, customer, voucher_plan, live_sync, provider):
    make_subscription(db, customer, voucher_plan)
    install(provider, [[sta_row(MAC_UNKNOWN)]])

    stats = sync_clients_and_traffic(db)

    assert stats.records_unattributed == 1
    assert stats.reasons["unknown_mac"] == 1
    orphan = db.query(SubscriptionTrafficRecord).one()
    assert orphan.subscription_id is None
    assert orphan.mac_normalized == "ffffff000009"
    assert sync.unattributed_traffic(db) == [orphan]


def test_unknown_portal_identity_is_not_guessed(
    db, customer, voucher_plan, live_sync, provider
):
    make_subscription(db, customer, voucher_plan, code="known-001")
    install(provider, [[sta_row(MAC_UNKNOWN, username="someone-else")]])

    stats = sync_clients_and_traffic(db)

    assert stats.reasons["unknown_identity"] == 1
    assert db.query(SubscriptionTrafficRecord).one().subscription_id is None


# --- aggregation ----------------------------------------------------------


def test_usage_aggregates_across_devices(db, customer, voucher_plan, live_sync, provider):
    """Device A 3 GB + device B 2 GB = 5 GB on the subscription."""
    sub = make_subscription(db, customer, voucher_plan, code="agg-0001")
    install(
        provider,
        [
            [
                sta_row(MAC_A, username="agg-0001", session=1, total=3 * 1024),
                sta_row(MAC_B, username="agg-0001", session=2, total=2 * 1024),
            ]
        ],
    )

    stats = sync_clients_and_traffic(db)

    assert stats.subscriptions_updated == 1
    per_device = sync.device_usage_mb(db, sub.id)
    assert per_device["aabbccddee01"] == Decimal("3072.000")
    assert per_device["aabbccddee02"] == Decimal("2048.000")
    assert sync.subscription_usage_mb(db, sub.id) == Decimal("5120.000")
    db.refresh(sub)
    assert float(sub.used_mb) == 5120.0
    assert float(sub.remaining_mb) == voucher_plan.quota_mb - 5120.0


def test_cumulative_counters_are_not_double_counted(
    db, customer, voucher_plan, live_sync, provider
):
    """Polling the same session twice must not bill the customer twice."""
    sub = make_subscription(db, customer, voucher_plan, code="cum-0001")

    install(provider, [[sta_row(MAC_A, username="cum-0001", session=11, total=1000)]])
    sync_clients_and_traffic(db)
    install(provider, [[sta_row(MAC_A, username="cum-0001", session=11, total=1500)]])
    sync_clients_and_traffic(db)

    assert len(records(db, sub.id)) == 2  # both samples kept as raw history
    assert sync.subscription_usage_mb(db, sub.id) == Decimal("1500.000")

    # A new session adds to the total instead of replacing it.
    install(provider, [[sta_row(MAC_A, username="cum-0001", session=22, total=200)]])
    sync_clients_and_traffic(db)
    assert sync.subscription_usage_mb(db, sub.id) == Decimal("1700.000")


def test_duplicate_samples_are_ignored(db, customer, voucher_plan, live_sync, provider):
    sub = make_subscription(db, customer, voucher_plan, code="dup-0001")
    row = sta_row(MAC_A, username="dup-0001", session=7, total=500)

    install(provider, [[row, dict(row)]])  # same reading twice in one page
    first = sync_clients_and_traffic(db)
    install(provider, [[dict(row)]])  # and again on the next poll
    second = sync_clients_and_traffic(db)

    assert first.records_processed == 1
    assert first.records_duplicate == 1
    assert second.records_processed == 0
    assert second.records_duplicate == 1
    assert len(records(db, sub.id)) == 1


def test_usage_breakdown_reports_each_device(db, customer, voucher_plan, live_sync, provider):
    sub = make_subscription(db, customer, voucher_plan, code="brk-0001")
    install(
        provider,
        [
            [
                sta_row(MAC_A, username="brk-0001", session=1, total=300),
                sta_row(MAC_B, username="brk-0001", session=2, total=700),
            ]
        ],
    )
    sync_clients_and_traffic(db)

    breakdown = sync.usage_breakdown(db, sub)
    assert breakdown["total_mb"] == 1000.0
    assert breakdown["source"] == "sta_counters"
    assert sorted(d["used_mb"] for d in breakdown["devices"]) == [300.0, 700.0]


# --- missing / malformed data --------------------------------------------


def test_missing_and_malformed_rows_are_rejected_not_guessed(
    db, customer, voucher_plan, live_sync, provider
):
    sub = make_subscription(db, customer, voucher_plan, code="msg-0001")
    install(
        provider,
        [
            [
                {"userIp": "10.0.0.1"},  # no MAC
                "not-a-row",  # malformed
                sta_row(MAC_A, username="msg-0001", up=None, down=None),  # no counters
            ]
        ],
    )

    stats = sync_clients_and_traffic(db)

    assert stats.reasons["missing_mac"] == 1
    assert stats.reasons["malformed_row"] == 1
    assert stats.reasons["missing_counters"] == 1
    assert stats.records_processed == 0
    # Presence is still recorded for the client that reported no counters.
    assert db.query(SubscriptionDevice).filter_by(subscription_id=sub.id).count() == 1


def test_unverified_counter_units_store_raw_and_bill_nothing(
    db, customer, voucher_plan, live_sync, provider, monkeypatch
):
    monkeypatch.setattr(settings, "RUIJIE_TRAFFIC_UNIT", "unknown")
    sub = make_subscription(db, customer, voucher_plan, code="unit-001")
    install(provider, [[sta_row(MAC_A, username="unit-001", total=999)]])

    stats = sync_clients_and_traffic(db)

    record = db.query(SubscriptionTrafficRecord).one()
    assert stats.records_processed == 1
    assert stats.reasons["traffic_unit_unverified"] == 1
    assert float(record.total_mb) == 0.0
    assert record.raw["units_unverified"] is True
    assert record.raw["counters_raw"]["total"] == 999
    db.refresh(sub)
    assert float(sub.used_mb) == 0.0


def test_sync_pages_until_the_last_partial_page(
    db, customer, voucher_plan, live_sync, provider, monkeypatch
):
    monkeypatch.setattr(settings, "RUIJIE_SYNC_PAGE_SIZE", 2)
    sub = make_subscription(db, customer, voucher_plan, code="pag-0001")
    fake = install(
        provider,
        [
            [
                sta_row(MAC_A, username="pag-0001", session=1, total=10),
                sta_row(MAC_B, username="pag-0001", session=2, total=20),
            ],
            [sta_row("AA:BB:CC:DD:EE:03", username="pag-0001", session=3, total=30)],
        ],
    )

    stats = sync_clients_and_traffic(db)

    assert fake.calls == [1, 2]
    assert stats.pages_fetched == 2
    assert sync.subscription_usage_mb(db, sub.id) == Decimal("60.000")


# --- job architecture -----------------------------------------------------


def test_job_run_records_attempt_success_and_counters(
    db, customer, voucher_plan, live_sync, provider
):
    make_subscription(db, customer, voucher_plan, code="job-0001")
    install(provider, [[sta_row(MAC_A, username="job-0001", total=42)]])

    run = job_base.run_job(db, STA_SYNC_JOB, sta_sync_handler)

    assert run.status == "succeeded"
    assert run.rows_touched == 1
    assert run.finished_at is not None
    assert run.meta["duration_ms"] >= 0
    assert run.meta["records_processed"] == 1
    assert run.meta["clients_seen"] == 1

    status = job_base.job_status(db, STA_SYNC_JOB)
    assert status["last_attempt_status"] == "succeeded"
    assert status["last_success_at"] is not None
    assert status["failure_count"] == 0
    assert status["records_processed"] == 1


def test_sync_failure_is_recorded_and_retry_succeeds(
    db, customer, voucher_plan, live_sync, provider
):
    make_subscription(db, customer, voucher_plan, code="fail-001")
    install(provider, error=RuijieTransportError("cloud unreachable"))

    failed = job_base.run_job(db, STA_SYNC_JOB, sta_sync_handler)
    assert failed.status == "failed"
    assert "cloud unreachable" in failed.error_message
    assert db.query(SubscriptionTrafficRecord).count() == 0

    install(provider, [[sta_row(MAC_A, username="fail-001", total=64)]])
    retried = job_base.run_job(db, STA_SYNC_JOB, sta_sync_handler)

    assert retried.status == "succeeded"
    assert retried.rows_touched == 1
    status = job_base.job_status(db, STA_SYNC_JOB)
    assert status["failure_count"] == 1
    assert status["last_attempt_status"] == "succeeded"
    assert db.query(JobRun).count() == 2


def test_timeout_failure_leaves_previous_usage_intact(
    db, customer, voucher_plan, live_sync, provider
):
    sub = make_subscription(db, customer, voucher_plan, code="tmo-0001")
    install(provider, [[sta_row(MAC_A, username="tmo-0001", session=1, total=800)]])
    job_base.run_job(db, STA_SYNC_JOB, sta_sync_handler)

    install(provider, error=RuijieTimeoutError("read timeout", endpoint="sta.currentUser"))
    run = job_base.run_job(db, STA_SYNC_JOB, sta_sync_handler)

    assert run.status == "failed"
    db.refresh(sub)
    assert float(sub.used_mb) == 800.0


def test_job_skips_cleanly_when_live_sync_is_disabled(db, monkeypatch):
    monkeypatch.setattr(settings, "RUIJIE_ENABLED", False)
    monkeypatch.setattr(settings, "RUIJIE_LIVE_STA_SYNC", False)

    run = job_base.run_job(db, STA_SYNC_JOB, sta_sync_handler)

    assert run.status == "succeeded"
    assert run.rows_touched == 0
    assert "RUIJIE_LIVE_STA_SYNC" in run.meta["skipped_reason"]


def test_scheduler_interval_is_configurable_and_off_by_default(monkeypatch):
    monkeypatch.setattr(settings, "STA_SYNC_SECONDS", 45)
    job = next(j for j in default_jobs() if j.name == STA_SYNC_JOB)
    assert isinstance(job, ScheduledJob)
    assert job.interval_seconds() == 45

    monkeypatch.setattr(settings, "WORKER_ENABLED", False)
    assert start_scheduler() is None


# --- manual import fallback ----------------------------------------------


def add_traffic_log(db, mac: str, mb: float, *, when: datetime, fingerprint: str):
    db.add(
        TrafficLog(
            mac_address=mac,
            traffic_mb=mb,
            online_time=when,
            fingerprint=fingerprint,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
    )
    db.flush()


def test_manual_import_remains_the_fallback_usage_source(db, customer, voucher_plan):
    """With live sync off, V1.00 traffic_logs still drive subscription usage."""
    assert settings.RUIJIE_LIVE_STA_SYNC is False
    sub = make_subscription(db, customer, voucher_plan, code="imp-0001")
    bind_device(db, sub, MAC_A)
    bind_device(db, sub, MAC_B)

    when = datetime.now(timezone.utc).replace(tzinfo=None)
    add_traffic_log(db, MAC_A, 3072.0, when=when, fingerprint="fp-a")
    add_traffic_log(db, "aa-bb-cc-dd-ee-02", 2048.0, when=when, fingerprint="fp-b")
    add_traffic_log(db, MAC_UNKNOWN, 500.0, when=when, fingerprint="fp-other")

    total = recompute_usage_from_import(db, sub)

    assert total == Decimal("5120.000")
    db.refresh(sub)
    assert float(sub.used_mb) == 5120.0
    snapshot = db.query(UsageSnapshot).filter_by(subscription_id=sub.id).one()
    assert snapshot.source == "import_mac_sum"


def test_live_sync_does_not_touch_v100_traffic_logs(
    db, customer, voucher_plan, live_sync, provider
):
    make_subscription(db, customer, voucher_plan, code="sep-0001")
    install(provider, [[sta_row(MAC_A, username="sep-0001", total=123)]])

    sync_clients_and_traffic(db)

    assert db.query(TrafficLog).count() == 0
    assert db.query(SubscriptionTrafficRecord).count() == 1

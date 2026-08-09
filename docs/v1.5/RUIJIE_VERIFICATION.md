# Ruijie Live API Verification — NetManager V1.5

**Role:** Experimental verification of Ruijie Cloud Open API capabilities required for V1.5.  
**Run date (UTC):** 2026-08-09T14:15:04Z  
**Harness:** `scripts/ruijie-tests/run_all.py` (isolated; not wired into production)  
**Official docs:** [Ruijie Cloud Help Center](https://cloud-as.ruijienetworks.com/help/#/), [API Reference Manual V2.0.3](https://cloud-as.ruijienetworks.com/help/#/ArticleList?id=7e875942927f4e3fb3e5736c8502c03c)  
**Related:** [`RUIJIE_API_NOTES.md`](./RUIJIE_API_NOTES.md), [`RUIJIE_CAPABILITY_MATRIX.md`](./RUIJIE_CAPABILITY_MATRIX.md), [`V1_00_BASELINE.md`](./V1_00_BASELINE.md)

### Environment observed for this run

| Item | Status |
| --- | --- |
| `RUIJIE_APPID` / `RUIJIE_SECRET` | **Not set** |
| `RUIJIE_GROUP_ID` / package IDs | **Not set** |
| `RUIJIE_ALLOW_MUTATIONS` | default `0` |
| Live Wi‑Fi / captive portal clients | **Not available** |
| Secrets in repo / logs / this document | **None** (by design) |

Decision for this execution (operator choice): produce harness + record live results as **BLOCKED** until credentials are supplied.

Result artifact from harness (local, gitignored JSON under `scripts/ruijie-tests/results/`): `latest.json` with `readiness: BLOCKED`.

---

## Result legend

| Result | Meaning |
| --- | --- |
| **PASS** | Live call matched expected documented behavior |
| **FAIL** | Live call executed but behavior did not match expectation |
| **BLOCKED** | Could not perform honestly (missing API / credentials / hardware / safety flag) — **no guessing** |

---

## Test records

### 1. API authentication — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `POST /service/api/oauth20/client/access_token?token=d63dss0a81e4415a889ac5b78fsc904a` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | `RUIJIE_APPID` / `RUIJIE_SECRET` not configured |
| **expected behavior** | HTTP 200, business `code=0`, `accessToken` returned |
| **result** | **BLOCKED** |
| **limitations** | Requires Ruijie-issued AppID/Secret after API application |

### 2. Generate voucher — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `POST /service/api/open/auth/voucher/create/{groupId}` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials and/or `RUIJIE_GROUP_ID` / `USER_GROUP_ID` / `PROFILE_ID`; mutations disabled by default |
| **expected behavior** | Creates voucher(s); returns `codeNo` list |
| **result** | **BLOCKED** |
| **limitations** | Mutating; enable only in lab with `RUIJIE_ALLOW_MUTATIONS=1` |

### 3. Custom voucher code — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `POST /service/api/open/auth/voucher/customerCreate/{groupId}/{code}` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials / package IDs / mutation flag |
| **expected behavior** | Accepts PathParam `code` (`xxxx-xxxx` / `xxxx-xxxx-xxxx`); business `code=0` |
| **result** | **BLOCKED** |
| **limitations** | Format edge cases and uniqueness still need live proof after unblocking auth |

### 4. Retrieve voucher — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `GET /service/api/open/auth/voucher/getList/{groupId}` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials and/or `RUIJIE_GROUP_ID` |
| **expected behavior** | Paged list with uuid/code/status |
| **result** | **BLOCKED** |
| **limitations** | — |

### 5. Voucher status — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `GET .../voucher/getList/{groupId}` → `status` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Same credential gate as retrieve |
| **expected behavior** | Observe `1` unused / `2` in-use / `3` expired |
| **result** | **BLOCKED** |
| **limitations** | Status `3` needs aged/exhausted vouchers even after auth works |

### 6. Voucher quota — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `getList` `quota`/`usedQuota`; `GET /service/api/intl/usergroup/list/{groupId}` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials / group ID |
| **expected behavior** | Readable quota counters; package quota in MB |
| **result** | **BLOCKED** |
| **limitations** | Unit consistency vs NetManager GB requires later burn test |

### 7. Voucher expiration — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | Package `timePeriod` + list `expiryTime`/`status` (behavioral) |
| **request** | Not sent (cannot be API-only) |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Requires waiting through package Period after portal activation on real Wi‑Fi |
| **expected behavior** | Voucher becomes unusable after period; status → `3` |
| **result** | **BLOCKED** |
| **limitations** | Short-period lab package + captive portal required |

### 8. Create fixed account — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `POST /service/api/open/auth/account/create/{groupId}` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials / package IDs / mutations flag |
| **expected behavior** | Business `code=0` creating username/password account |
| **result** | **BLOCKED** |
| **limitations** | Use `nmtest_*` usernames only; never log passwords |

### 9. Retrieve fixed account — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `GET /service/api/open/auth/account/getList/{groupId}` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials / group ID |
| **expected behavior** | List accounts with status/quota fields |
| **result** | **BLOCKED** |
| **limitations** | Docs/examples may return passwords — sanitize always |

### 10. Update fixed account — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `POST /service/api/open/auth/account/update/{groupId}` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials / mutations / prior test account |
| **expected behavior** | Updates `password` / `userGroupId` for known `uuid` |
| **result** | **BLOCKED** |
| **limitations** | Depends on successful create of `nmtest_*` account |

### 11. Disable/delete fixed account — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `DELETE /service/api/open/auth/account/delete/{groupId}` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials; delete flag off; **disable API not documented** |
| **expected behavior** | Delete removes account; disable would suspend without delete (unsupported in docs) |
| **result** | **BLOCKED** |
| **limitations** | Disable/suspend: **NOT DOCUMENTED**. Delete requires `RUIJIE_ALLOW_DELETE=1` in lab only. Manual also shows POST example — method mismatch needs live check |

### 12. Online clients — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `POST /logbizagent/logbiz/api/sta/sta_users` (`staType=currentUser`) |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials / group ID |
| **expected behavior** | Current online STA list |
| **result** | **BLOCKED** |
| **limitations** | May need separate logbiz permission even when token works for groups |

### 13. MAC information — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `sta_users` + `GET /service/api/open/v1/dev/user/current-user` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials / group ID |
| **expected behavior** | MAC fields present; optional `mac` filter works |
| **result** | **BLOCKED** |
| **limitations** | MAC format (colon vs dotted) needs live samples |

### 14. Client traffic — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | STA `wifiUp`/`wifiDown`; current-user `flow*`; entitlement `usedQuota` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials / group ID |
| **expected behavior** | Readable per-client / entitlement counters |
| **result** | **BLOCKED** |
| **limitations** | Correlation to voucher code / account username still UNKNOWN |

### 15. Historical traffic — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `sta_users` `staType=onofflineUserHistory`; optional `flow/show/hour` |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials / group ID (`RUIJIE_TEST_SN` also unset) |
| **expected behavior** | History rows returned; offline timing discoverable |
| **result** | **BLOCKED** |
| **limitations** | Per-customer billing CDR completeness UNKNOWN even after API succeeds |

### 16. Connection timing — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `onlineTime` on STA/current-user; end time via history schema |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Missing credentials; end-time field names not conclusively documented |
| **expected behavior** | Start time present; end/offline time identified |
| **result** | **BLOCKED** |
| **limitations** | Keep V1.00 Excel `Offline Time` until history schema proven |

### 17. Disconnect client — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | **n/a** — no open API in Manual V2.0.3 |
| **request** | Not sent (refused) |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Harness correctly refuses to invent a kick/disconnect endpoint |
| **expected behavior** | Force logout / kick STA via API |
| **result** | **BLOCKED** |
| **limitations** | Cloud UI “Client Disconnect” is not a documented REST API ([capability matrix](./RUIJIE_CAPABILITY_MATRIX.md)) |

### 18. Two concurrent devices — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | Package `noOfDevice` / `maxClients` (behavioral) |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Needs concurrent=2 package + three real Wi‑Fi clients on captive portal |
| **expected behavior** | Third simultaneous device cannot remain online |
| **result** | **BLOCKED** |
| **limitations** | API field observation alone does not prove enforcement |

### 19. Voucher exhaustion behavior — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | Package quota + `usedQuota` / status (behavioral) |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Needs tiny-quota package, portal login, and traffic burn |
| **expected behavior** | Access unusable when quota exhausted |
| **result** | **BLOCKED** |
| **limitations** | No voucher disable API to simulate exhaustion |

### 20. Account expiration behavior — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | Package Period + account `status=3` (behavioral) |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Needs short-period package and wait after first activation |
| **expected behavior** | Account unusable after Period |
| **result** | **BLOCKED** |
| **limitations** | Delete-as-revoke is a separate lab path once credentials exist |

### 21. Reactivation after new payment/provisioning — **BLOCKED**

| Field | Value |
| --- | --- |
| **endpoint** | `customerCreate` / voucher create / account create\|update |
| **request** | Not sent |
| **sanitized response** | n/a |
| **HTTP status** | n/a |
| **actual behavior** | Depends on create + deny-after-expire/exhaust + successful re-provision on live network |
| **expected behavior** | New provision restores access only after confirmed payment |
| **result** | **BLOCKED** |
| **limitations** | Compose after tests 03/08/19/20 pass in lab |

---

## Summary table

| # | Capability | Result |
| --: | --- | --- |
| 1 | API authentication | **BLOCKED** |
| 2 | Generate voucher | **BLOCKED** |
| 3 | Custom voucher code | **BLOCKED** |
| 4 | Retrieve voucher | **BLOCKED** |
| 5 | Voucher status | **BLOCKED** |
| 6 | Voucher quota | **BLOCKED** |
| 7 | Voucher expiration | **BLOCKED** |
| 8 | Create fixed account | **BLOCKED** |
| 9 | Retrieve fixed account | **BLOCKED** |
| 10 | Update fixed account | **BLOCKED** |
| 11 | Disable/delete fixed account | **BLOCKED** (disable undocumented) |
| 12 | Online clients | **BLOCKED** |
| 13 | MAC information | **BLOCKED** |
| 14 | Client traffic | **BLOCKED** |
| 15 | Historical traffic | **BLOCKED** |
| 16 | Connection timing | **BLOCKED** |
| 17 | Disconnect client | **BLOCKED** (no documented API) |
| 18 | Two concurrent devices | **BLOCKED** |
| 19 | Voucher exhaustion behavior | **BLOCKED** |
| 20 | Account expiration behavior | **BLOCKED** |
| 21 | Reactivation after payment | **BLOCKED** |

Counts: **PASS 0 · FAIL 0 · BLOCKED 21**

---

## How to unblock (lab checklist)

1. Obtain AppID/Secret from Ruijie (`service_rj@ruijienetworks.com` application process).  
2. Copy `scripts/ruijie-tests/.env.example` → `.env` and set values (never commit).  
3. Create Cloud UI packages for quota + unlimited with concurrent devices = 2.  
4. Set `RUIJIE_GROUP_ID`, `RUIJIE_USER_GROUP_ID`, `RUIJIE_PROFILE_ID`.  
5. On a **lab** tenant only: `RUIJIE_ALLOW_MUTATIONS=1` (and `RUIJIE_ALLOW_DELETE=1` only when testing delete).  
6. Re-run: `cd scripts/ruijie-tests && python run_all.py`  
7. Perform hardware behavioral tests (07, 18, 19, 20, 21) with captive portal clients.  
8. Update this document from the new sanitized `results/latest.json` (do not paste secrets).

---

### V1.5 API Readiness

# BLOCKED

**Why:** No live Ruijie API call could be executed in this environment. AppID/Secret and group/profile IDs are absent, mutations are intentionally disabled, and several required behaviors (disconnect, quota exhaustion, period expiry, dual-device enforcement, reactivation) additionally need captive-portal hardware or are **not documented** as REST APIs.

Until authentication succeeds and the critical provisioning/enforcement blockers from [`RUIJIE_CAPABILITY_MATRIX.md`](./RUIJIE_CAPABILITY_MATRIX.md) are lab-proven, NetManager must not claim live Ruijie enforcement. V1.00 CSV/import usage remains the only verified traffic path in-repo.

---

*Harness location: `scripts/ruijie-tests/`. Production app code unchanged.*

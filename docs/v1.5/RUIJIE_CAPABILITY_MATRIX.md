# Ruijie Capability Verification Matrix — NetManager V1.5

**Purpose:** Decide what may be coded now vs what must be lab-tested before relying on it.  
**Inputs:** [`V1_00_BASELINE.md`](./V1_00_BASELINE.md), [`RUIJIE_API_NOTES.md`](./RUIJIE_API_NOTES.md), official Help Center ([cloud-as.ruijienetworks.com/help](https://cloud-as.ruijienetworks.com/help/#/)), especially [API Reference Manual V2.0.3](https://cloud-as.ruijienetworks.com/help/#/ArticleList?id=7e875942927f4e3fb3e5736c8502c03c).  
**Date:** 2026-08-09  
**Live Ruijie account/device testing performed:** No  
**Application code written for this matrix:** No

### Verification levels (only these)

| Level | Meaning |
| --- | --- |
| **VERIFIED** | Docs alone are complete enough to implement the capability safely, **or** it was proven against a real Ruijie environment. Endpoint existence alone is not enough. |
| **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | Official docs describe an endpoint/field/workflow, but permission grants, formats, units, side effects, or timing must be confirmed live. |
| **NOT DOCUMENTED** | Needed capability has no official open-API (or conclusive Help) description. |
| **NOT SUPPORTED** | Docs describe a different mechanism that excludes this capability, or explicitly lack a matching API where one would be expected. |
| **UNKNOWN** | Conflicting docs, example/table mismatch, or behavior cannot be classified from available evidence. |

### Column notes

- **Required for V1.5:** Based on V1.5 goals inferred from baseline + Agent Rules (live Ruijie provision, quota/time enforcement, ≤2 concurrent devices, payment reactivation) and the capabilities list in this task.  
- **Ruijie API:** Concrete endpoint or “UI / package only” / “none”.  
- **Risk:** Impact if assumed wrong in NetManager.

Official base: `{CloudUrlPrefix}` e.g. `https://cloud-as.ruijienetworks.com`.

---

## Capability matrix

| Capability | Required for V1.5 | Ruijie API | Verified? | Evidence | Implementation approach | Risk |
| --- | --- | --- | --- | --- | --- | --- |
| API authentication (AppID/Secret → access token) | **Yes** | `POST /service/api/oauth20/client/access_token?token=d63dss0a81e4415a889ac5b78fsc904a` body `{appid,secret}` → `accessToken` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | API Manual §2.1.1; Appendix codes `1`/`3`/`4`/`5`/`1009`. Access requires Ruijie application ([community process](https://community.ruijie.com/forum.php?mod=viewthread&tid=29026)). Idle 30‑min vs 30‑day wording conflict in §1.4. | Connector stores AppID/Secret server-side; obtain token; send `access_token` QueryParam on all calls; refresh on `code=4`. | **High** — no AppID grant = no integration; mis-handled expiry breaks all ops. |
| Token refresh | **Yes** | `GET /service/api/token/refresh?appid=&secret=&access_token=` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | API Manual §2.1.2 | Scheduled refresh + reactive refresh on `code=4`. | Medium — incorrect refresh loop / leaked tokens in query logs. |
| Resolve network `groupId` | **Yes** (prerequisite) | `GET /service/api/group/single/tree?depth=BUILDING&access_token=` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | API Manual §2.2.1 | Map NetManager site → Cloud `groupId` at setup. | High — wrong group provisions to wrong network. |
| List user groups / packages (profiles) | **Yes** (prerequisite) | `GET /service/api/intl/usergroup/list/{group_Id}?pageIndex=&pageSize=&access_token=` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | API Manual §2.7.1 returns `id`, `authProfileId`, `quota` (MB), `timePeriod`, `noOfDevice`, rate limits, `bindMac`. | Pre-create Cloud packages for plans; NetManager stores package IDs. | High if package fields units/`noOfDevice` misread. |
| Create package / set quota/period/concurrent via API | **Yes** (ops) | **None in open API** | **NOT DOCUMENTED** | Manual lists list-only §2.7.1; create/edit is Cloud UI User Management (`6b61d7e4…`). | Operators create packages in Cloud UI; NetManager only binds to IDs. | Medium — manual ops dependency; drift if packages edited by hand. |
| Generate voucher (Ruijie-generated code) | **Optional** (prefer custom codes) | `POST /service/api/open/auth/voucher/create/{groupId}` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | API Manual §2.3.1; params `quantity`≤500, `profile`, `userGroupId`; returns `codeNo`, `status`, `limitClients`, `expiryTime`. | Fallback if NetManager accepts Ruijie codes; store returned `codeNo`/`uuid`. | Medium — code ownership split from NetManager voucher table. |
| Custom voucher code | **Yes** | `POST /service/api/open/auth/voucher/customerCreate/{groupId}/{code}` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | API Manual §2.3.2 PathParam `code` format `xxxx-xxxx` or `xxxx-xxxx-xxxx`; body `groupId`,`profile`,`userGroupId`. Response only `{code:0,msg:OK.}`. Charset/uniqueness beyond format **not** documented. | Format NetManager codes to documented pattern (or map through a Ruijie-safe encoding); call after payment; persist mapping. | **High** — V1.00 codes (free-form unique strings) may not fit format; collisions/`tenantId` unknown. |
| Voucher quota (assign / observe) | **Yes** | Assign: via package `quota` (§2.7.1 / UI). Observe: voucher `getList` example fields `quota`,`usedQuota`. | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | §2.7.1: quota in **MB**, `0`=unlimited. §2.3.3 example shows `quota`/`usedQuota`. Create APIs do **not** take quota JsonParam. | Prebuild packages (e.g. 10 GB → 10240 MB); attach on create; poll `usedQuota`. Keep V1.00 MAC math as secondary/audit until Ruijie counters trusted. | **High** — unit ambiguity; NetManager `quota_gb` vs Ruijie MB; enforcement timing unknown. |
| Voucher expiration (time period) | **Yes** | Package `timePeriod` / UI Period; create response `expiryTime` (“from activated time”); status `3` expired | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | §2.3.1 `expiryTime` note; User Management Period “counted after client passes authentication”; §2.3 status enum. | Packages encode subscription length; NetManager stores its own `ends_at` for business; poll Ruijie status. | High — clock/activation semantics may diverge from NetManager start_date rules. |
| Voucher status query | **Yes** | `GET /service/api/open/auth/voucher/getList/{groupId}?start=&pageSize=` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | §2.3.3: status `1` unused, `2` in-use, `3` expired; paging 1–200. | Sync job pages list; map to NetManager subscription state. | Medium — incomplete field table vs rich examples; pagination cost. |
| Disable / delete voucher | **Yes** (enforcement) | **None** | **NOT DOCUMENTED** | Notes §3.3: no update/disable/delete voucher API in V2.0.3. | Cannot hard-revoke voucher via open API; must rely on package auto expiry/quota or untested workarounds — **do not invent endpoints**. | **Blocker** for Agent Rules “revoke/disable” on voucher plans. |
| Create fixed account | **Yes** (unlimited plans) | `POST /service/api/open/auth/account/create/{groupId}` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | §2.4.1: `username`,`password`,`profileId`,`userGroupId`,`vpnEnable`. Example still shows legacy `samTransfer/...` URL. | After payment: create with unlimited/`quota=0` package; store credentials encrypted; UI charset docs (&lt;32, alnum+\_) from User Management Help — confirm via API. | High — path example inconsistency; password policy uncertainty. |
| Update account | **Yes** (renew/reset) | `POST /service/api/open/auth/account/update/{groupId}` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | §2.4.4: `uuid`,`password`,`userGroupId` only. | Password reset / move to renewed package via `userGroupId`. | Medium — no direct expiry/quota fields; package switch side effects unknown. |
| Disable / suspend account | **Yes** (enforcement) | **No dedicated disable endpoint** | **NOT DOCUMENTED** | Notes: `disableStatus` in examples without definition; no suspend API. | Do not implement disable claim; consider delete (below) after lab proof of session cutoff. | **Blocker** relative to Agent Rules wording. |
| Delete account | **Yes** (hard revoke option) | `DELETE /service/api/open/auth/account/delete/{groupId}` body account `names[]` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | §2.4.2; method DELETE vs example POST inconsistency. | On cancel/exhaust: delete credentials if lab proves immediate deny + disconnect; recreate on renew. | High — destructive; method mismatch; recreate UX. |
| Account expiration (status / period) | **Yes** | Package Period + `getList` status `1/2/3`; summary `getStatusSummary` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | §2.4.3 status filter; §2.4.6 `expired` count; User Management Period definition. | Mirror voucher expiry approach; NetManager owns calendar expiry too. | Medium-High — activation-based period vs NetManager wall-clock. |
| Account reset | **Nice-to-have** | `POST .../account/reset/{groupId}` | **UNKNOWN** | §2.4.5 exists; semantics not defined (usage wipe? bindings?). | Do not use in V1.5 until Ruijie clarifies + lab test. | High if assumed wrong. |
| Online client lookup | **Yes** | `POST /logbizagent/logbiz/api/sta/sta_users` `staType=currentUser`; also `GET /service/api/open/v1/dev/user/current-user` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | §2.5.1, §3.0. Community: logbiz may return permission error despite valid token. | Poll online clients; attach MACs to subscriptions. | High — separate API permission scope. |
| Client MAC lookup / filter | **Yes** | `sta_users` optional JsonParam `mac`; current-user list includes `mac` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | §2.5.1 optional `mac`; §3.0 `mac` field. MAC format (dotted vs colon) not standardized in manual. | Normalize MAC like V1.00 usage service when matching. | Medium — format mismatch (same as V1.00 R1). |
| Client traffic (live counters) | **Yes** (usage sync) | `sta_users` `wifiUp/wifiDown/wifiUpDown`; `current-user` `flowUp/flowDown/flowUpDown`; voucher/account `usedQuota` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | §2.5.1, §3.0, §2.3.3/§2.4.3 examples. No voucher-keyed traffic API. | Prefer Ruijie `usedQuota` for enforcement truth; STA flows for device attribution / UI. Keep V1.00 import path intact. | **High** — units, correlation to username/voucher code undocumented. |
| Historical traffic (customer billing) | **Yes** | Partial: `staType=onofflineUserHistory`; device `flow/show/hour`; appflow §2.6.10/§2.9 | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** (device/app); **UNKNOWN** (per-customer history completeness) | History endpoint documented; example row looks online-like; no guaranteed voucher CDR API. | Do not replace V1.00 Excel import yet; dual-track until history proven. | High — silent under-billing / over-billing. |
| Connection start time | **Yes** | `onlineTime` on §2.5.1 / §3.0 | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | Response fields documented; epoch ms. | Store for session/device timeline. | Low-Medium. |
| Connection end / disconnect time | **Yes** | Intended via `onofflineUserHistory` | **UNKNOWN** | History mode documented; **no documented offline/end timestamp field** in published example. | Lab-capture history payload schema before coding; keep Excel `Offline Time` as V1.00 fallback. | High for offline analytics. |
| Disconnect / kick client | **Yes** (Agent Rules) | **None in open API** | **NOT DOCUMENTED** | Manual keyword/search: no kick/logout/disconnect. UI “Client Disconnect” is Cloud UI feature (`6b61d7e4…`), not REST. | Document as unsupported via API; NetManager can mark subscription exhausted but cannot promise immediate STA kick. | **Blocker** for “disconnect active clients where supported”. |
| Two concurrent-device enforcement | **Yes** | Package concurrent / `noOfDevice`; voucher `limitClients`/`maxClients`; account `maxClients` | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | User Management Concurrent devices (Y for voucher/account); §2.7.1 `noOfDevice`; create responses `limitClients`. Not a create JsonParam on voucher/account create. | Preconfigure packages with concurrent=2; verify live that third device is refused / displace behavior. | High if relying on UI Client Disconnect without API. |
| Traffic synchronization (live → NetManager) | **Yes** | Combination: `usedQuota` + STA/current-user + optional device flow | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | Notes §6; V1.00 still owns CSV pipeline ([baseline](./V1_00_BASELINE.md)). | New Ruijie sync job **alongside** import; never silently replace production import with mocks ([AGENT_RULES](../../AGENT_RULES.md)). | High — dual sources can disagree. |
| Quota enforcement (make access unusable) | **Yes** | Primary: package Quota product behavior. Monitor: `usedQuota`/status. **No** expire-now/disable voucher API. Account **delete** optional. | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** (monitor + package); **UNKNOWN** (live cutoff immediacy); voucher hard revoke **NOT DOCUMENTED** | User Management Quota Y; notes §7 enforcement conclusion. | (1) Correct packages. (2) NetManager marks exhausted. (3) Lab: does Ruijie auto-block at quota? (4) Accounts: test delete. (5) Do not claim kick. | **Blocker** until lab proves auto-block or substitute. |
| Subscription expiration enforcement | **Yes** | Package Period + status `3`; monitor lists | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** (status); **UNKNOWN** (session kill timing) | Period definition activation-based; status enums documented. | Same pattern as quota: package Period + NetManager calendar + poll status; accounts may delete. | **Blocker** for hard cutover SLAs. |
| Reactivation after payment | **Yes** | Voucher: new `customerCreate` / `create`. Account: `create` and/or `update` (`userGroupId`/`password`); delete+recreate path | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | Create/update/delete documented; “renew in place” semantics after expire **not** fully specified. | Payment confirmed → provision new code/account or recreate; record result; never restore on claim alone. | High — leftover expired credentials; duplicate usernames. |
| Portal authentication (voucher / account login) | **Yes** | Cloud Captive Portal config (**not** open REST provision API) | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | Captive Portal Help `75bca1ae…`: login options Voucher / Account / One-click, etc. | Configure SSID portal once in Cloud; NetManager only supplies credentials via voucher/account APIs. | Medium — portal misconfig blocks all sales. |
| Portal customization (HTML) | **Optional** | Cloud UI HTML template upload — **no open API** | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** (as UI workflow) | Help `8f8dbe…` Customizing Portal Page. | Ops uploads zip in Cloud; not a NetManager coding task unless product requires branded portal. | Low for core billing if default portal OK. |
| Post-login redirect | **Optional** | Template `loadConfig.json` → `post_url` (max 512 bytes) | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | Portal customize Help `8f8dbe…`. | Set in portal template; verify on live portal after auth. | Low-Medium phishing risk if mis-set. |
| Correlate STA to voucher code / account username | **Yes** (multi-device usage) | Not clearly present in STA examples | **UNKNOWN** / borderline **NOT DOCUMENTED** | §2.5.1 example has MAC/IP/`userName` unclear as auth identity for vouchers. | Lab: authenticate known voucher/account; inspect STA/`current-user` identity fields; may need MAC binding package. | **High** for multi-device tracking. |

---

## Cross-cutting gates (not single capabilities)

| Gate | Verified? | Note |
| --- | --- | --- |
| AppID/Secret issued for tenant | **NOT** until ops complete | Process email to `service_rj@ruijienetworks.com` |
| logbiz / STA permission scope | **DOCUMENTED BUT REQUIRES DEVICE/ACCOUNT TEST** | Community failure mode with valid token |
| Rate limits | **NOT DOCUMENTED** | No QPS table in V2.0.3 |
| V1.00 CSV/upload/voucher math | **VERIFIED** (codebase; unrelated to live Ruijie API) | Must remain intact ([baseline must-not-break](./V1_00_BASELINE.md)) |

Nothing in the **live Ruijie open API** rows above is marked **VERIFIED**, because no real-environment execution was performed and several critical behavioral details remain ambiguous even where endpoints exist.

---

## BLOCKERS

Must be experimentally tested (and/or vendor-clarified) **before** coding enforcement-sensitive or credentials-sensitive flows:

1. **Obtain working AppID/Secret and confirm token grant** on `cloud-as` (and which APIs are scoped).  
2. **Custom voucher `customerCreate`**: accept real NetManager codes (or forced `xxxx-xxxx` mapping); uniqueness errors; whether `tenantId` required; confirm code appears usable on portal.  
3. **Package prep**: create V1.5 packages (quota plan e.g. 10 GB + period + concurrent=2; unlimited period + concurrent=2) in Cloud UI; confirm §2.7.1 list shows expected `quota`/`timePeriod`/`noOfDevice`.  
4. **Quota auto-enforcement**: after `usedQuota` reaches limit, confirm portal auth fails / sessions die — and **when**.  
5. **Period auto-enforcement**: after Period elapses from first activation, confirm status→`3` and access denied.  
6. **Account delete as revoke**: whether delete immediately blocks login and existing sessions; DELETE vs POST example.  
7. **No voucher disable/delete API**: decide acceptable product workflow if Ruijie cannot hard-revoke vouchers mid-cycle.  
8. **No disconnect REST API**: confirm there is truly no kick; accept incomplete Agent Rules disconnect step or find UI-only/ops workaround.  
9. **STA permission**: prove `sta_users` + `current-user` work with same token as voucher APIs.  
10. **Identity correlation**: prove STA/`current-user` can be mapped to voucher code or account username (and MAC formats).  
11. **`usedQuota` trust**: units, update latency, match vs NetManager MAC/`traffic_mb` math.  
12. **Account create path**: prove `open/auth/account/create` (not only legacy `samTransfer` example) works; password charset.  
13. **Reactivation path**: expired voucher → new custom code; expired/deleted account → recreate without collisions.  
14. **Idle token expiry (30 min) vs 30 days**: prove actual cloud behavior.  
15. **History schema**: `onofflineUserHistory` must expose end/offline times if NetManager needs connection end time from live API.

Until blockers **1–8** and **10–13** are resolved with lab evidence, **do not** implement production “revoke/disconnect/reactive enforcement” as if Ruijie hard-cut is guaranteed.

---

## SAFE TO IMPLEMENT

Safe **now** as scaffolding / documentation-aligned work that does **not** claim live enforcement is proven (and must not break V1.00 — see baseline):

1. **Ruijie provider interface stubs** + config for CloudUrlPrefix / AppID / Secret / groupId / package IDs (secrets in env only).  
2. **Token client** (obtain + refresh + `code=4` handling) behind feature flag; integration tests with **recorded fixtures**, not production claims.  
3. **Read-only Cloud bootstrap UI/tools**: fetch groups tree + user-group packages once credentials exist (still lab-gated for production enable).  
4. **NetManager plan → Ruijie package ID mapping** model (data model + admin config), without assuming live create-package API.  
5. **Voucher code formatter** that converts NetManager codes into `xxxx-xxxx` / `xxxx-xxxx-xxxx` candidates (with migration plan for legacy free-form codes).  
6. **Outbox / audit events** for intended provision/revoke/renew transitions (Agent Rules audit step) — execute against Ruijie only after lab OK.  
7. **Preserve V1.00** upload → traffic → MAC-normalized usage recalculation unchanged as fallback/audit source of truth.  
8. **Portal ops runbook** (Captive Portal login options = Voucher + Account; optional HTML `post_url`) — configuration docs, not app code.  
9. **Contract tests** from API Manual request/response examples (golden files) for create voucher / customerCreate / account create/update/delete / getList / groups / usergroup list.  
10. **Capability flags** in NetManager: `ruijie.kick_supported=false`, `ruijie.voucher_delete_supported=false` until proven otherwise.

Not “safe to claim complete”: anything that marks customer access revoked/restored in Ruijie without lab evidence from BLOCKERS.

**Implementation status (Agent 9):** items 1, 2, 5, 9, and 10 of this list are built in
`backend/app/providers/network/ruijie/` — see [`RUIJIE_PROVIDER.md`](./RUIJIE_PROVIDER.md).

**Implementation status (Agent 10):** items 4 (plan → package binding) and 6 (outbox /
audit events) are consumed by subscription provisioning — see
[`PROVISIONING.md`](./PROVISIONING.md). Because BLOCKER 2 is unproven,
`RUIJIE_CUSTOM_VOUCHER_CODES` defaults to **false** and customer-chosen codes fall back to
Ruijie-generated ones instead of being faked. Verification status of every capability below
is unchanged: the code exists, the lab evidence does not.
Writes require `RUIJIE_ALLOW_MUTATIONS=true` (default false) and undocumented
capabilities are refused in code. No row above changes verification level: the
provider is tested only against mocked responses.

**Implementation status (Agent 11):** items 7 (STA client list) and 8 (traffic counters) are
consumed by the synchronization job — see [`TRAFFIC_SYNC.md`](./TRAFFIC_SYNC.md). The job is
gated by `RUIJIE_LIVE_STA_SYNC` (default false) and only ever reads. Two matrix unknowns are
handled explicitly rather than assumed away: STA → voucher/account correlation is optional in
the mapping chain (a MAC that resolves to nobody is stored unattributed), and counter units
stay unconverted while `RUIJIE_TRAFFIC_UNIT=unknown`, so no MB figure is invented. Verification
tests 12–16 remain BLOCKED; the code is exercised against mocks only.

**Implementation status (Agent 12):** enforcement consumes only what this matrix supports — see
[`ENFORCEMENT.md`](./ENFORCEMENT.md). Quota and expiry cutoff are NetManager-owned and always
applied. Network revocation uses **account delete §2.4.2 only**, behind `RUIJIE_ACCOUNT_DELETE_REVOKE`
and `RUIJIE_ALLOW_MUTATIONS` (both default false); for vouchers the code returns
`mechanism="not_documented"` and says so in the audit event, the admin API, and
`subscription.last_error` rather than reporting a revoke that did not happen. Client disconnect is
reported unsupported unless `RUIJIE_CLIENT_KICK` is on. Restoration adds a read-back verification
through the documented list APIs (§2.3.3 / §2.4.3), and distinguishes "the provider says it is
absent" from "the provider could not be reached". Blockers 4–8 are unchanged; the code is
exercised against mocks only.

---

## Mapping to Agent Rules

| Agent Rules step | Matrix reality | Code |
| --- | --- | --- |
| Mark subscription quota exhausted / expired in NetManager | Safe (NetManager-owned). | Implemented |
| Revoke/disable network access via verified Ruijie mechanism | **Not verified**; vouchers lack disable/delete API; accounts may delete after lab proof. | Account delete behind flags; voucher revoke refused as undocumented |
| Disconnect active clients where supported | **Not documented** as REST → treat as unsupported unless lab finds another channel. | Attempted only behind `RUIJIE_CLIENT_KICK`; otherwise reported unsupported |
| Provision/reactivate after confirmed payment | Documented create/update/customerCreate paths — **require lab** before production. | Restoration gate with read-back verification |

---

## Sources

- [Ruijie Cloud Help Center](https://cloud-as.ruijienetworks.com/help/#/)  
- [Ruijie Cloud API Reference Manual V2.0.3](https://cloud-as.ruijienetworks.com/help/#/ArticleList?id=7e875942927f4e3fb3e5736c8502c03c)  
- [Customizing Portal Page](https://cloud-as.ruijienetworks.com/help/#/ArticleList?id=8f8dbe1094a64077b978009ed3ba0fcf)  
- Internal: `docs/v1.5/RUIJIE_API_NOTES.md`, `docs/v1.5/V1_00_BASELINE.md`, `AGENT_RULES.md`

*End of matrix. No application implementation included.*

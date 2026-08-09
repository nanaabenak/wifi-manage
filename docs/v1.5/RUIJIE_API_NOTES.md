# Ruijie Cloud API Notes — NetManager V1.5

**Status:** Documentation analysis only (no implementation).  
**Primary sources studied:** official Ruijie Cloud Help Center articles (content retrieved via Help Center `docsInfo` → COS JSON).  
**Analysis date:** 2026-08-09.

---

## Source map (read this first)

| Document | Help Center article ID | Official URL |
| --- | --- | --- |
| **Ruijie Cloud API Reference Manual V2.0.3** (open API) | `7e875942927f4e3fb3e5736c8502c03c` | [ArticleList?id=7e875942…](https://cloud-as.ruijienetworks.com/help/#/ArticleList?id=7e875942927f4e3fb3e5736c8502c03c) |
| **Customizing Portal Page** (not open API) | `8f8dbe1094a64077b978009ed3ba0fcf` | [ArticleList?id=8f8dbe…](https://cloud-as.ruijienetworks.com/help/#/ArticleList?id=8f8dbe1094a64077b978009ed3ba0fcf) |
| Help Center home | — | [https://cloud-as.ruijienetworks.com/help/#/](https://cloud-as.ruijienetworks.com/help/#/) |
| Configuring Captive Portal Policies | `75bca1aefcf341b99a3c6b324bd7311b` | Help `#/ArticleList?id=75bca1ae…` |
| User Management (Account / Voucher / User Group UI) | `6b61d7e442974ab7a5762b02c1791c5a` | Help `#/ArticleList?id=6b61d7e4…` |
| Client Blocklist and Allowlist | `0d78d47f9103455cbe9b7313ef122529` | Help `#/ArticleList?id=0d78d47f…` |
| Recommended Solutions for Captive Portal Authentication | `cfcdf998c4084e6d87082bfb83b81dd3` | Help `#/ArticleList?id=cfcdf998…` |
| Reyee EG WISPr Hotspot API Document | `854cba7504cb452c89743704ae7c8392` | Help `#/ArticleList?id=854cba75…` |
| Ruijie Reyee WiFiDog Hotspot API | `4f324cfa2e3447e0a37d78a65e062239` | Help `#/ArticleList?id=4f324cfa…` |

**Important clarification:** The URL fragment supplied for this task (`id=8f8dbe1094a64077b978009ed3ba0fcf`) is the **Customizing Portal Page** guide. The **open REST API** document Ruijie staff cite in community posts is **Ruijie Cloud API Reference Manual V2.0.3** (`id=7e875942927f4e3fb3e5736c8502c03c`). Both were analyzed.

**Regional cloud prefix used in Asia community examples:** `https://cloud-as.ruijienetworks.com`  
In the manual this is written as `{CloudUrlPrefix}` / `{{cloudserver}}`.

**Access gate (process, not an endpoint):** AppID/Secret and API permission are obtained by application to Ruijie (`service_rj@ruijienetworks.com` — Customer Name, Email, Country, API Purpose, User Role VAD/SUB/SI; often device SNs). Community confirmation: [API Access to Ruijie Cloud](https://community.ruijie.com/forum.php?mod=viewthread&tid=29026).

---

## 1. API overview

### What the open API is

From API Manual §1.3–1.5:

- Northbound **REST** APIs over HTTP(S).
- Uniform URI prefix form: `http://ip:port/service/api/` (domain form allowed).
- Encoding: **UTF-8**.
- Body type for JSON APIs: `Content-Type: application/json`.
- Parameter styles: **JsonParam** (body), **PathParam**, **QueryParam**.
- Methods used: GET, POST, DELETE, PUT.
- Success HTTP layer: **HTTP 200** means transport success; business success/failure is in JSON `code` / `msg`.

### High-level capability surface documented in V2.0.3

| Area | Manual sections | Present? |
| --- | --- | --- |
| OAuth-style access token + refresh | 2.1 | Yes |
| Network groups | 2.2 | Yes |
| Voucher create / custom code / list | 2.3 | Yes |
| Auth account CRUD-ish + reset + summary | 2.4 | Yes |
| Client online/offline history | 2.5 | Yes |
| Devices, flow trend, ports, events, CPU/mem, PoE | 2.6 | Yes |
| User groups / voucher packages (profiles) | 2.7 | Yes |
| WiFi insert/update | 2.8 | Yes |
| Reyee EG application / peak traffic | 2.9 | Yes |
| Current client list | 3.0 | Yes |
| Device history logs | 3.1 | Yes |
| Kick / force logout / disconnect STA API | — | **Not in manual** |
| Delete / disable voucher API | — | **Not in manual** |
| Create/update user-group package (quota/period) via API | — | **Not in manual** (UI: User Management) |

### NetManager product mapping (context only)

| NetManager product | Documented Ruijie mechanism | Notes |
| --- | --- | --- |
| Quota plans | Voucher + User Group package (`quota`, `timePeriod`, `noOfDevice`) | Voucher APIs create codes against an existing profile |
| Unlimited plans | Fixed auth account + User Group package (`quota` may be unlimited / 0) | Account APIs create username/password against profile |
| Max 2 concurrent devices | User Group **Concurrent devices** / package `noOfDevice` / response `maxClients` / `limitClients` | Set on **package**, not as free-form field on every create call |
| Custom NetManager voucher code | §2.3.2 `customerCreate/{groupId}/{code}` | See hard requirement verdict below |
| Live usage across devices | Voucher/account `usedQuota`; client STA history `wifiUp`/`wifiDown`; current-user flows | Granularity differs by endpoint — see Traffic |

---

## 2. Authentication

### 2.1 Access prerequisites

| Item | Documented? | Detail |
| --- | --- | --- |
| `appid` | Yes | Assigned by Ruijie Cloud backend (§2.1.1) |
| `secret` | Yes | Assigned by Ruijie Cloud backend (§2.1.1) |
| Permission to call APIs | Yes (process) | Must be authorized; unauthorized → response code `5` / “Unauthorized API access” (Appendix) |
| NetManager users vs Ruijie users | Implied | Manual: Ruijie Cloud authenticates the third-party app identity; NetManager end-customers are not described as Ruijie Cloud login users |

### 2.1.1 Get an Access Token

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/oauth20/client/access_token?token={fixed}` |
| **Method** | `POST` |
| **Purpose** | Obtain `accessToken` for subsequent API calls |
| **Required QueryParam** | `token` = `d63dss0a81e4415a889ac5b78fsc904a` (manual: “no need change this value”) |
| **Required JsonParam** | `appid` (string), `secret` (string) |
| **Optional parameters** | None documented |
| **Response** | `code`, `msg`, `accessToken` |
| **Limitations** | Requires pre-issued AppID/Secret; community reports “Login failed” / permission errors when access not granted |
| **NetManager use case** | Bootstrap connector auth before any voucher/account/traffic call |

**Request example (manual):**

```bash
curl -X POST 'http://{{cloudserver}}/service/api/oauth20/client/access_token?token=d63dss0a81e4415a889ac5b78fsc904a' \
  -H 'Content-Type: application/json' \
  -d '{"appid":"Tartestxxxxx","secret":"Dartestxxxxx"}'
```

**Response example (manual):**

```json
{
  "code": 0,
  "msg": "OK.",
  "accessToken": "jJVmxTfIVok7D0ol5z9Q6oCMkHJPEERl"
}
```

### 2.1.2 Refreshing a Token

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/token/refresh?appid={}&secret={}&access_token={}` |
| **Method** | `GET` |
| **Purpose** | Refresh token |
| **Required QueryParam** | `appid`, `secret`, `access_token` |
| **Response** | `code`, `msg`, `accessToken` |
| **NetManager use case** | Long-running worker renews token without full re-onboarding |

### Token expiry / refresh rules (§1.4 + §2.1.1)

Documented statements (both appear in §1.4; do not collapse them without verification):

1. Default expiration time of `access_token` is **30 days**.
2. Third-party apps must treat response **`code == 4`** as **token expired** (“Token is overdued.” in Appendix).
3. Additional §1.4 sentence: **“The token expires if it is neither used for access within 30 minutes. The expired token cannot be used for access but it can be updated. The expiration time (30 minutes) starts from the last access or update.”**

Idle-vs-absolute expiry interaction is **not further clarified** in the manual → listed under UNKNOWN.

### How tokens are sent

§1.5.2: every RESTful API carries QueryParam:

| Parameter | Mandatory | Description |
| --- | --- | --- |
| `access_token` | M | Assigned token; must be returned as-is |

### 2.1.3 Get Account Detail (org / Ruijie tenant account)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/org/account/info?access_token={}` |
| **Method** | Documented under authorization APIs (see manual §2.1.3) |
| **Purpose** | Get Ruijie Cloud account/org detail for the authenticated app identity |
| **NetManager use case** | Health check / tenant binding verification |

### Permissions & “Unauthorized”

Appendix response code **`5`**: “Unauthorized API access.”  
Community reproduction: token can be valid for group tree while `/logbizagent/logbiz/api/sta/sta_users` returns permission error depending on grant scope ([forum thread](https://community.ruijie.com/forum.php?mod=viewthread&tid=29026)). **Exact permission matrix is not published in the manual.**

### Rate limits

| Topic | Verdict |
| --- | --- |
| Explicit QPS / rate-limit / throttle documentation in API Manual V2.0.3 | **NOT DOCUMENTED** |
| Related “API execute timeout” | Appendix code `7` |
| “API execution is in progress” | Appendix code `25` (`running`) |

---

## 3. Voucher APIs

Prerequisites before voucher create:

1. Resolve **network `groupId`** via §2.2.1 Get Network Group List.
2. Resolve **user group `id`** and **`authProfileId` / profile UUID** via §2.7.1 Get User Group List.
3. Package policy (quota, period, concurrent devices, rate limits, bind MAC) is configured in Cloud **User Management → User Group** UI (Help article `6b61d7e4…`), not via a documented open create-package API.

### Custom voucher code — HARD REQUIREMENT VERDICT

### **SUPPORTED**

Documented dedicated API: **§2.3.2 Receive Customized Voucher**  
(`Type: voucher/customerCreate`).

| Item | Documented value |
| --- | --- |
| **Field name** | PathParam **`code`** |
| **Endpoint** | `{CloudUrlPrefix}/service/api/open/auth/voucher/customerCreate/{groupId}/{code}` |
| **Method** | `POST` |
| **Allowed format** | Manual: `xxxx-xxxx`, `xxxx-xxxx-xxxx` |
| **Length / charset rules beyond format** | **NOT DOCUMENTED** in API manual |
| **Uniqueness behavior** | **NOT DOCUMENTED** (collision / reuse response unknown) |
| **Validation rules** | Only the format note above is documented |
| **Also required body** | `groupId`, `profile`, `userGroupId` |

**Not supported by Generate Voucher (§2.3.1):** that API auto-generates codes returned as `codeNo` / list codes. It has **no** JsonParam for caller-supplied voucher code.

UI note (User Management): Cloud UI generate path offers alphanumeric/alphabetic/numeric and length **6–9** for auto generation — that UI rule is **not** stated as applying to `customerCreate`.

#### Example request (manual §2.3.2)

```bash
curl --request POST \
  "https://Server.ruijienetworks.com/service/api/open/auth/voucher/customerCreate/{groupId}/{code}?access_token=C0116BF86B66497C9B5733B15240EDA3&tenantId=209" \
  --header "Content-Type: application/json" \
  --data '{
    "groupId":"1789",
    "profile":"66693400473348729256354243919059",
    "userGroupId":"3862"
  }'
```

#### Example response (manual §2.3.2)

```json
{
  "code": 0,
  "msg": "OK."
}
```

(`tenantId` appears in the curl example; it is **not** listed in the parameter tables for this endpoint → treat as UNKNOWN whether required.)

---

### 3.1 Generate Voucher (§2.3.1)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/open/auth/voucher/create/{groupId}` |
| **Method** | `POST` |
| **Purpose** | Create one or more vouchers with system-generated codes |
| **Required PathParam** | `groupId` |
| **Required QueryParam** | `access_token` |
| **Required JsonParam** | `quantity` (≤ 500), `profile` (profile UUID from §2.7.1 `authProfileId`), `userGroupId` |
| **Optional JsonParam** | `firstName`, `lastName`, `Email`/`email`, `phone`, `comment` (alias) |
| **Response (documented fields)** | nested `voucherData` with `count`, `list[]` containing `uuid`, `codeNo`, `status`, `profileId`, `expiryTime`, `limitClients`, identity fields |
| **Status enum** | `1` unused, `2` in-use, `3` expired |
| **`expiryTime`** | “counted begin from activated time” (manual) |
| **`limitClients`** | concurrent clients allowed for the voucher code |
| **Limitations** | No custom code; quantity cap 500; package must pre-exist |
| **NetManager use case** | Only if NetManager accepts Ruijie-generated codes instead of NetManager codes |

**Request example:**

```bash
curl --request POST \
  "https://{{server}}/service/api/open/auth/voucher/create/{groupId}" \
  --header "Content-Type: application/json" \
  --data '{
    "quantity": 2,
    "profile":"30113648274480073538014045592098",
    "userGroupId":18067,
    "firstName":"test1",
    "lastName":"william",
    "email":"test@gmail.com",
    "phone":"21025522",
    "comment":"alias1"
  }'
```

**Response excerpt:** returns `codeNo` values such as `"4zr45r"`, `"gfkhrw"` with `limitClients: 3`, `status: "1"`.

### 3.2 Query Voucher List (§2.3.3)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/open/auth/voucher/getList/{groupId}` |
| **Method** | `GET` |
| **Purpose** | Page through vouchers for a network group |
| **Required PathParam** | `groupId` |
| **Required QueryParam** | `access_token`, `start` (0-based index), `pageSize` (1–200) |
| **Response fields (table + example)** | `uuid`, `codeNo` / example also uses `voucherCode`, `status`, `profileId`, `expiryTime`, `limitClients`; example also includes `timePeriod`, `usedTime`, `maxClients`, `currentClients`, `quota`, `usedQuota`, upload/download rate limits, `bindMac`, `packageName` |
| **NetManager use case** | Reconcile Ruijie voucher state/usage with NetManager DB |

**Quota monitoring fields present in example response (not all repeated in the parameter table):** `quota`, `usedQuota`.

### 3.3 Voucher capabilities **not** documented as APIs

| Capability | In API Manual V2.0.3? |
| --- | --- |
| Update voucher | No |
| Disable voucher | No |
| Delete voucher | No |
| Force logout of voucher session | No |
| Unbind MAC via API | No (UI: Bind/Unbind MAC when package enables Bind MAC — Japan wiki / UI guides) |
| Change voucher quota/expiry after create via API | No (owned by package + activation rules) |

---

## 4. Account APIs (fixed / authentication accounts)

### 4.1 Add Account (§2.4.1)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/open/auth/account/create/{groupId}` |
| **Method** | `POST` |
| **Purpose** | Create fixed authentication account |
| **Required PathParam** | `groupId` |
| **Required QueryParam** | `access_token` |
| **Required JsonParam** | `username`, `password`, `profileId`, `userGroupId`, `vpnEnable` |
| **Optional JsonParam** | `comment` (alias; type shown as Double in table — treat table type as documentation inconsistency) |
| **Response** | `code`, `msg` |
| **Limitations** | UI docs (User Management): username/password &lt; 32 chars, letters/numerals/underscores — **API manual does not restate charset** |
| **NetManager use case** | Provision unlimited-plan credentials after purchase |

**Note:** Example curl in manual still shows an older `samTransfer/account/create/...` URL while the typed endpoint is `open/auth/account/create/{groupId}`. Prefer the typed URL; treat path discrepancy as UNKNOWN if live behavior differs.

### 4.2 Delete Account (§2.4.2)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/open/auth/account/delete/{groupId}` |
| **Method** | `DELETE` (example curl shows POST — inconsistency) |
| **JsonParam** | `names` — account names array |
| **Purpose** | Delete accounts |
| **NetManager use case** | Deprovision on revoke/cancellation **if** product policy is delete-not-expire |

### 4.3 Query Account List (§2.4.3)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/open/auth/account/getList/{groupId}` |
| **Method** | `GET` |
| **Optional filters** | `start`, `pageSize`, `createBegin`, `createEnd`, `status`, `name` |
| **Status filter values** | `1` not Actived; `2` Actived; `3` Expired |
| **Response fields (example)** | `uuid`, `username`, `password`, `expiryTime`, `status`, `quotalimit`, `usedQuota`, `maxUplink`, `maxDownlink`, `timePeriod`, `currentClients`, `maxClients`, `usedTime`, `profileId`, `profileName` |
| **NetManager use case** | Sync unlimited-plan entitlement / usage / concurrency |

### 4.4 Update Account Information (§2.4.4)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/open/auth/account/update/{groupId}` |
| **Method** | `POST` |
| **Required JsonParam** | `uuid`, `password`, `userGroupId` |
| **Purpose** | Update password / user group association |
| **NetManager use case** | Credential reset / move between packages via `userGroupId` change |

**Limitation:** No documented fields for directly setting expiry, quota, or disable flag on this update API.

### 4.5 Reset Account Information (§2.4.5)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/open/auth/account/reset/{groupId}` |
| **Method** | `POST` |
| **JsonParam** | `names` (account names) — body shown as JSON array in example |
| **Purpose** | Reset account information (exact reset semantics beyond name list **not elaborated**) |
| **NetManager use case** | Possibly clear usage/bindings — **UNKNOWN** until vendor clarifies |

### 4.6 Get All Account Information / status summary (§2.4.6)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/open/auth/account/getStatusSummary/{groupId}` |
| **Method** | `GET` |
| **Response** | `total`, `used`, `expired` |
| **NetManager use case** | Admin dashboard counters |

### Account disable / suspend

- No dedicated **disable/suspend account** endpoint in §2.4.
- Response examples elsewhere contain `disableStatus: 0` **without a field definition** → **NOT DOCUMENTED** as a controllable API parameter.
- Deletion is documented; expiration status `3` is documented as a **filter/query** value.

---

## 5. Client APIs

### 5.1 Client Online/Offline history (§2.5.1)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/logbizagent/logbiz/api/sta/sta_users?access_token={}` |
| **Method** | `POST` |
| **Purpose** | Current online clients **or** historical online/offline records |
| **Required JsonParam** | `groupId`, `pageSize`, `pageIndex`, `staType` |
| **`staType` values** | `"currentUser"` = current online; `"onofflineUserHistory"` = history |
| **Optional filters** | `mac`, `ssid`, `sn` |
| **Example response fields** | `mac`, `userIp`, `onlineTime`, `activeTime`, `ssid`, `sn`, `deviceAliasName`, `band`, `channel`, `rssi`, `uplinkRate`, `downlinkRate`, `wifiUp`, `wifiDown`, `wifiUpDown`, `updateTime`, building fields |
| **Granularity** | Per STA record for requested `staType`; paging required |
| **Limitations** | Permission frequently scoped separately from group APIs (community); username / voucher code correlation **not clearly returned** in the example |
| **NetManager use case** | Live device presence + MAC inventory for a voucher/account; partial traffic via `wifiUp`/`wifiDown` on online/history rows |

### 5.2 Current client information (§3.0)

| Field | Value |
| --- | --- |
| **Endpoint** | `GET /service/api/open/v1/dev/user/current-user` |
| **Query params** | `group_id`, `page_index`, `page_size`, `access_token` (manual marks some optional) |
| **Purpose** | Current client list with identity + wireless traffic counters |
| **Response fields** | `mac`, `ip`, `onlineTime`, `userName`, `linkedDevice`, `deviceName`, `groupName`, `flowUp`, `flowDown`, `flowUpDown`, rates, `ssid`, manufacturer/OS/model classification, etc. |
| **NetManager use case** | Correlate online MACs to plans; observe wireless usage counters |

### Client history beyond §2.5.1

§3.1 **Obtain Device History Log** documents device management logs (`GET /service/api/open/v1/dev/{sn}/devicemgtlogs` / related §2.6.5), not full STA session CDR export. Treat full historical CDR beyond `sta_users` as **UNKNOWN / limited**.

---

## 6. Traffic APIs

Every traffic endpoint below is **device/group/application scoped as documented**. None of the open-API traffic endpoints is documented as “exact voucher-code traffic for billing period” solely by voucher ID.

### 6.1 Device flow trend — last 24h class (§2.6.2)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/logbizagent/logbiz/api/flow/show/hour?access_token={}` |
| **Method** | `POST` |
| **Required body** | `sn`, `startDate`, `endDate` (timestamps ms) |
| **Returns** | time series points with `rxBytes`, `txBytes`, `rxPkts`, `txPkts`, `timeStamp` (example spacing ~10 minutes) |
| **Granularity** | **Hour/trend series for a device SN** over requested window (title: last 24 hours; body allows start/end) |
| **Scope** | Gateway/device flow — **not per MAC / not per voucher** |
| **NetManager use case** | Site health / capacity; not primary per-customer quota ledger |

### 6.2 Application traffic statistics (§2.6.10)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/logbizagent/logbiz/api/eg/appflow/statistic/data-minute/appname` |
| **Method** | `POST` |
| **Required** | `groupId`, `sn`, `endTime`, `pageIndex`, `pageSize`; `startTime` optional |
| **Returns** | per-`appName` / `appGroupName` with `upFlow`, `downFlow`, `upDownFlow` |
| **Granularity** | Application-name aggregates;  
  - if `startTime` null → “latest real-time data”;  
  - if both set → aggregate over period |
| **Scope** | Gateway SN + group — **not per MAC** |
| **NetManager use case** | Optional insight / abuse detection; not voucher accounting by itself |

### 6.3 Reyee Gateway – Traffic Statistics (§2.9)

Documented open/v1 routes:

| Method | Endpoint | Purpose / granularity (as documented) |
| --- | --- | --- |
| GET | `/service/api/open/v1/dev/eg/appflow/data-minute/appgroup` | App-group series (minute-named path) |
| GET | `/service/api/open/v1/dev/eg/appflow/data-day/appgroup` | App-group daily |
| POST | `/service/api/open/v1/dev/eg/appflow/data-minute/appname` | App-name minute path |
| POST | `/service/api/open/v1/dev/eg/appflow/data-day/appname` | App-name daily |
| GET | `/service/api/open/v1/dev/peekflow/intf/trend` | Peak rate trend for interface / `global` |

**Peak rate special description (§2.9.5):**

| Window | Returned granularity |
| --- | --- |
| &lt; 2 days | 5-minute data |
| 2–10 days | 30-minute data |
| &gt; 10 days | 2-hour data |

### 6.4 Client-level traffic fields (not dedicated traffic APIs)

| Source | Fields | Granularity |
| --- | --- | --- |
| §2.5.1 `sta_users` | `wifiUp`, `wifiDown`, `wifiUpDown`, rates | Per client record / query type |
| §3.0 `current-user` | `flowUp`, `flowDown`, `flowUpDown`, rates | Current clients |

### 6.5 Voucher/account quota counters (entitlement usage)

| Source | Fields | Notes |
| --- | --- | --- |
| Voucher getList example | `quota`, `usedQuota` | Units for `quota` in package API are **MB** (§2.7.1). Voucher list example values (`200`, `100`) should be interpreted carefully vs package units |
| Account getList | `quotalimit`, `usedQuota` | Same caution on unit consistency |
| §2.7.1 packages | `quota` = “Each Voucher Traffic Volume Limit (**MB**), **0 means no limited**” | Profile-level |

**No documented API** returns application traffic **keyed by voucher code** or **account username** alone for arbitrary historical windows with guaranteed billing semantics.

---

## 7. Disconnect / enforcement APIs

### Documented open-API mechanisms for stopping access

| Mechanism | Documented? | Details |
| --- | --- | --- |
| Disconnect / kick client / force logout / terminate session REST API | **No** in API Manual V2.0.3 | Keyword search: no disconnect/kick/logout endpoints |
| Delete auth account | **Yes** | §2.4.2 |
| Delete voucher | **No** | — |
| Disable voucher/account endpoint | **No** | — |
| Blacklist MAC via open API | **No** | Blocklist/Allowlist is a **UI/config feature** (Help `0d78d47f…`), not listed in API Manual V2.0.3 |
| Package auto-expiry / quota | **Product behavior (UI + package fields)** | See below; not an “enforcement API call” |

### UI-documented Client Disconnect (not proven as REST)

User Management Help (`6b61d7e4…`):

- User Group has **Client Disconnect**.
- When concurrent devices are limited, new clients cannot connect once limit exceeded.
- **Client Disconnection** allows manually disconnecting clients to free slots.
- Supported on Reyee EG local auth (R360+) and cloud auth — **as a Cloud UI capability**, not as a documented open API in V2.0.3.

### Quota exhausted / subscription expired — what Ruijie documents

#### A) Package-driven limits (User Management + §2.7.1)

User Group parameters applied to **Voucher** and **Account** (Cloud Auth table):

| Parameter | Voucher | Account |
| --- | --- | --- |
| Concurrent devices | Y | Y |
| Period > Total duration | Y | Y |
| Quota | Y | Y |
| Max upload/download rate | Y | Y |
| Bind MAC on first use | Y | Y |

Definitions (User Management):

- **Period**: maximum validity time; **“counted after the client passes authentication and successfully accesses the Internet.”**
- **Quota**: maximum data transfer.
- §2.7.1: `quota` in MB; `0` = unlimited; `timePeriod` present on package objects; `noOfDevice` / bindMac / rate limits returned.

Japan Cloud voucher wiki / PoC guides also state packages can customize **concurrent users, time period, and data quota**, with statuses such as **Activated** / **Depleted** for MAC unbind UI — product language, not open-API status codes.

#### B) API-visible status / usage

| Object | Status values | Usage fields |
| --- | --- | --- |
| Voucher | `1` unused, `2` in-use, `3` expired (§2.3) | `usedQuota`, `quota` (list example) |
| Account | filter `1` not Actived, `2` Actived, `3` Expired (§2.4.3) | `usedQuota`, `quotalimit`, `timePeriod`, `usedTime` |

#### C) What is **not** documented as an API-enforced recipe

| Desired NetManager action | Documented automatic Ruijie behavior? | Documented API action? |
| --- | --- | --- |
| When quota exhausted → voucher unusable | Product/package behavior implied; **exact online-session cutoff timing not specified in open API** | No “expire-now” voucher API |
| When subscription period expires → unusable | Status `3` / expired counters exist; period counted from activation (voucher expiryTime note / UI Period def) | No dedicated expire API |
| Immediately prevent reconnection | Not as a documented session kill API | Closest documented credentials action: **delete account**; voucher delete **not documented** |
| Immediate client disconnection | UI Client Disconnect feature | **No REST endpoint in V2.0.3** |
| Profile modification to cut access | UI user group edit | No open update-package API |

**Enforcement conclusion (evidence-based):**

1. **Primary documented control plane** for quota + validity + concurrent-device=2 is **pre-created User Group / auth profile packages**, then create voucher/account against that package.
2. **Monitor** via voucher/account list fields (`usedQuota`, status).
3. **Open API does not document** a kick/disconnect call or voucher disable/delete for hard cutover.
4. Account **delete** is the only hard deprovision API clearly listed for fixed accounts.
5. Do **not** invent “call disconnect endpoint X” — it is not in V2.0.3.

---

## 8. Portal APIs

Portal behavior is primarily **Cloud configuration documentation**, not northbound voucher open APIs.

### Captive Portal Policies (Help `75bca1ae…`)

Documented login options include:

- **One-click Login** — no username/password; Access Duration / Access Times Per Day.
- **Voucher** — documentation text mentions login with a **random eight-digit password** (UI description; open API examples return alphanumeric codes — inconsistency to treat carefully).
- **Account** — username/password.
- Also SMS / Registration / social options depending on mode.
- **Seamless Online** + **Seamless Online Period** after first success.
- Local EG authentication/acceleration options for supported Reyee EG models.

### Custom HTML portal (Help `8f8dbe…` — user-supplied article)

Setting Mode = **HTML customization**. Editable files:

| File | Documented keys / role |
| --- | --- |
| `loadConfig.json` | `post_url` (post-login redirect, max 512 bytes); `oneclick_validity` (0–720 minutes, 0 unlimited); `oneclick_times` (0–10/day, 0 unlimited); `up_rate` & `down_rate` (0–1000 Mbps, 0 unlimited); `login_options` = `voucher` \| `fixaccount` \| `pass`; `lang` |
| `css/index.css` | Look/layout |
| `js/language.js` | Multilingual text |
| `js/index.js` | Page logic |

Upload as zip; preview in Cloud.

### Recommended portal solutions (Help `cfcdf998…`)

Points to EG WISPr / WiFiDog for external hotspot/RADIUS-style integrations; concurrent client limits & MAC binding described as product features. These are **separate API families** from Cloud Open API voucher create.

### Portal vs NetManager

| Need | Path |
| --- | --- |
| Keep Ruijie captive portal, NetManager drives codes/accounts | Use open voucher/account APIs + packages |
| Fully custom external portal | WISPr / WiFiDog docs (separate articles) — out of scope of §2.3/2.4 unless explicitly productized |

---

## 9. Device / network APIs

### Network groups (§2.2.1)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/group/single/tree?depth=BUILDING&access_token={}` |
| **Method** | `GET` |
| **`depth`** | `LOCATION` \| `BUILDING` \| `DEVICE` |
| **Returns** | Nested `groups` / `subGroups` with `groupId`, `name`, `timezone`, `type` |
| **NetManager use case** | Map site → `groupId` for all auth APIs |

Also §2.2.2 **Add Network** exists (create group) — details in manual; only needed if NetManager provisions Cloud projects.

### Devices (§2.6.1.1)

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/maint/devices?access_token={}` |
| **Method** | `GET` |
| **Required** | `access_token`, `common_type` (AP \| Switch \| Gateway), `group_id` |
| **Optional** | `product_type`, paging params as in manual |
| **Purpose** | List APs / switches / gateways |
| **NetManager use case** | Inventory; pick `sn` for traffic APIs |

### Other device health APIs (manual)

| Section | Capability |
| --- | --- |
| 2.6.3 | Device ON/OFF status |
| 2.6.4 | Gateway port status |
| 2.6.5 / 3.1 | Device event / history logs |
| 2.6.6 | CPU and memory (`/logbizagent/logbiz/api/sys/current_performance`) |
| 2.6.7 | Switch port status |
| 2.6.8–2.6.9 | Switch PoE port / power |

### User groups / packages (§2.7.1) — critical for NetManager plans

| Field | Value |
| --- | --- |
| **Endpoint** | `{CloudUrlPrefix}/service/api/intl/usergroup/list/{group_Id}?pageIndex={start}&pageSize={pageSize}&access_token={}` |
| **Method** | `GET` |
| **Returns** | `id`, `userGroupName`, `authProfileId`, `quota` (MB), `downloadRateLimit`, `uploadRateLimit`, `bindMac`, `noOfDevice`, `timePeriod`, `packageType`, … |
| **NetManager use case** | Map “10 GB / GHS 20” and “Monthly unlimited + 2 devices” to Ruijie package IDs before provisioning |

---

## 10–13. Request / response examples, required parameters, errors

(Canonical examples already included under each endpoint.)

### Uniform required QueryParam

For nearly all APIs after login: **`access_token`** (M).

### Appendix response codes (API Manual)

| Code | Message | Meaning |
| --- | --- | --- |
| `0` | N/A | Success |
| `1` | Appid is invalid. | Bad appid |
| `2` | Parameter value is invalid. | Bad request params |
| `3` | Token is invalid. | Invalid token |
| `4` | Token is overdued. | Expired token — refresh/reacquire |
| `5` | Unauthorized API access. | Not permitted for this API |
| `7` | API execute timeout. | Timeout |
| `25` | running | Still running |
| `-1002` | service internal error | Contact Ruijie |
| `1009` | Login failed, cause: {} | Login failure detail |

Code bands:

- `code > 0`: service logic problem — developer must handle  
- `-50 ≤ code ≤ -1`: auth/verification/service exception  
- `code < -50`: internal — contact platform  

HTTP: **200** = request processed at transport layer; still inspect JSON `code`.

---

## 14. Rate limits

**NOT DOCUMENTED** in Ruijie Cloud API Reference Manual V2.0.3 (no QPS, burst, or per-tenant throttle tables).

Only related signals: timeout (`7`), running (`25`), and general permission denials.

---

## 15. API limitations (integration-relevant)

1. **API access is gated** — AppID/Secret + R&D authorization; not self-serve for all accounts.
2. **No documented voucher delete/disable** endpoint.
3. **No documented client kick/disconnect** REST endpoint in V2.0.3.
4. **Package creation/update (quota, period, concurrent=2) is not in open API** — Cloud UI / existing packages only (as of this doc set).
5. **Generate Voucher** cannot set custom codes; use **`customerCreate`**.
6. **Custom code format** documented only as `xxxx-xxxx` / `xxxx-xxxx-xxxx`.
7. **Traffic APIs are mostly device/application scoped**; voucher billing should not assume SN flow APIs equal customer quota.
8. **Examples contain inconsistencies** (`samTransfer` vs `open/auth`, DELETE vs POST, `Email` vs `email`, `tenantId` appearing without table entry, field tables vs rich examples).
9. **Token idle 30 minutes vs 30-day absolute** dual wording needs live verification.
10. **Permission scope is opaque** — some logbiz endpoints may fail despite valid token.
11. Cap: UI states max **50,000** accounts and vouchers, **20** user groups (User Management Easy Sharing notes).
12. NetManager’s own users/auth remain separate; Ruijie AppID authenticates the connector.

---

## 16. Security considerations

1. Protect **`appid` / `secret` / `access_token`** as cloud-admin credentials; store server-side only.
2. Tokens appear in **query strings** — risk of proxy/access-log leakage; prefer TLS always; avoid logging full URLs.
3. Account `getList` example returns **passwords in cleartext** — treat responses as secret material.
4. Custom HTML portal edits are powerful (`post_url`, JS); constrain who can upload.
5. WISPr/WiFiDog paths (if used later) introduce external auth surfaces — separate review.
6. Least privilege: request only APIs NetManager needs; community shows partial grants.
7. Rotate/refresh tokens per §2.1.2; handle `code=4` universally.
8. Do not embed Ruijie credentials in the NetManager frontend.

---

## NetManager enforcement design constraints (documentation-bound)

### Quota plans (vouchers)

| Goal | Documented approach |
| --- | --- |
| Issue code NetManager already chose | `POST .../voucher/customerCreate/{groupId}/{code}` with package profile sized to plan |
| Concurrent devices ≤ 2 | Package **Concurrent devices / `noOfDevice`** = 2 before create |
| Become unusable at quota/time end | Rely on **package Quota + Period** product enforcement + monitor `usedQuota` / status; **no** documented disable/kick API |
| Restore/renew after purchase | Create new custom voucher / new code under appropriate package; **or** regenerate via generate API if NetManager switches to Ruijie codes |

### Unlimited plans (accounts)

| Goal | Documented approach |
| --- | --- |
| Provision | `account/create` with unlimited/`quota=0` package |
| Expire | Package **Period** + account status `3`; optional **delete** for hard remove |
| Restore/renew | `update` (userGroupId/password) and/or recreate; reset semantics unclear |
| Concurrent ≤ 2 | Package concurrent devices |

### Usage across devices

| Goal | Documented approach |
| --- | --- |
| Track MACs | `sta_users` + `current-user`; voucher/account `currentClients`/`maxClients` |
| Track consumption | Prefer voucher/account `usedQuota` for entitlement; use STA flow fields as supplemental — **unit/semantics validation required live** |

---

### UNKNOWN / UNVERIFIED CAPABILITIES

Anything below was **not conclusively established** by the official docs reviewed:

1. **Exact character set / length / uniqueness rules** for `customerCreate` `{code}` beyond `xxxx-xxxx` / `xxxx-xxxx-xxxx`.
2. Whether `tenantId` query param is required on voucher/account calls (present in examples, absent from many tables).
3. Whether `groupId` PathParam type is always integer vs string UUID (examples mix numeric IDs and UUID-looking `groupId` in responses).
4. **Idle 30-minute vs 30-day** token expiry precedence.
5. Precise meaning of account **`reset`** (usage wipe? password? bindings?).
6. Meaning/control of response field **`disableStatus`** (seen in examples only).
7. Whether package **Quota** auto-disconnects existing live sessions immediately at exhaustion (vs blocking new auth only).
8. Whether voucher status transitions to expired **automatically** when `usedQuota >= quota` (list shows `usedQuota`; no API state-machine doc).
9. Unit consistency: package `quota` documented in **MB** vs voucher list example integers / account `quotalimit`.
10. Open API support for **unbind MAC**, **print voucher**, **email voucher**.
11. Open API for **blocklist/allowlist** MAC enforcement.
12. Open API for **Client Disconnect** UI action.
13. Full schema of `onofflineUserHistory` rows (example shows an online-like object).
14. Correlate STA rows to **voucher code** / **auth username** fields reliably.
15. Rate limits / quotas on API call volume.
16. Permission scoping matrix across `/service/api/*` vs `/logbizagent/*`.
17. Live correctness of outdated example paths (`samTransfer/...`).
18. Whether Generate Voucher UI “8-digit” marketing equals API `codeNo` format.
19. Register Authentication Account Management §3.2 detailed behavior (sparse/overlapping content in export).
20. Whether creating a customized voucher returns the code in body (manual response is only `{code:0,msg:OK.}`).
21. Side effects of changing `userGroupId` on account update after the account is activated (quota/time reset?).
22. Asia (`cloud-as`) vs global (`cloud`) behavioral deltas.

---

## Appendix — Official links used

- [Ruijie Cloud Help Center](https://cloud-as.ruijienetworks.com/help/#/)
- [Ruijie Cloud API Reference Manual V2.0.3](https://cloud-as.ruijienetworks.com/help/#/ArticleList?id=7e875942927f4e3fb3e5736c8502c03c)
- [Customizing Portal Page](https://cloud-as.ruijienetworks.com/help/#/ArticleList?id=8f8dbe1094a64077b978009ed3ba0fcf)
- Mirror regional entry: [cloud.ruijienetworks.com Help API article](https://cloud.ruijienetworks.com/help/#/ArticleList?id=7e875942927f4e3fb3e5736c8502c03c)
- Community application process references: [API Access thread](https://community.ruijie.com/forum.php?mod=viewthread&tid=29026), [appid/secret thread](https://community.ruijienetworks.com/forum.php?mod=viewthread&tid=8538)

---

*End of documentation analysis. No code, SDKs, or NetManager implementation changes are included by design.*

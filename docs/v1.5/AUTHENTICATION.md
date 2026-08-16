# V1.5 Authentication & Authorization

**Status:** Implemented (Agent 8).
Related: [`ARCHITECTURE.md`](./ARCHITECTURE.md) §5, [`DATABASE_DESIGN.md`](./DATABASE_DESIGN.md), [`BACKEND_FOUNDATION.md`](./BACKEND_FOUNDATION.md).

Scope: accounts, sessions, roles, and account security. No payment or Ruijie behavior.

---

## 1. Actors and roles

| Actor | Table | Token claims | Dependency |
| --- | --- | --- | --- |
| Admin | `admin_users` (V1.00) | `sub=username`, `role=admin`, `uid`, `jti` | `get_current_admin` |
| Customer | `customers` (V1.5) | `sub=email`, `role=customer`, `uid`, `jti` | `get_current_customer` |

One issuer, one signing key, role carried in the claim. Role checks happen in the
dependency layer, so every protected route inherits them:

- A `role=customer` token on an admin route → **403** (`get_current_user` rejects non-admin roles).
- A `role=admin` token on a customer route → **403**.
- Missing or malformed token → **401**.
- `customers.status != 'active'` → **403** on every authenticated request, and login is refused.

## 2. Sessions and logout

JWTs stay stateless for signature/expiry, but each issued token also records an
`auth_sessions` row keyed by a random `jti`. Every authenticated request checks the
`jti` and rejects revoked (or missing) sessions with **401**.

| Action | Effect |
| --- | --- |
| `POST /api/v1/customers/logout` / `POST /api/v1/auth/logout` | Revoke the calling token |
| Same endpoints with `{"all_sessions": true}` | Revoke every session for that actor |
| Customer password change | Revoke all customer sessions (forces re-login) |
| Password reset confirm | Revoke all customer sessions |
| Admin password change | Revoke all admin sessions **except** the caller's (keeps V1.00 UX) |

**V1.00 compatibility:** tokens minted before this change carry no `jti` and remain
valid until natural expiry. Only tokens that carry a `jti` are checked for revocation.

Session listing: `GET /api/v1/customers/me/sessions`, `GET /api/v1/auth/sessions`
(own sessions only; no token material is ever returned).

## 3. Password handling

- Storage: bcrypt (`app/core/security.py`), unchanged from V1.00.
- Minimum length enforced at schema level (8 chars) and in reset (`PASSWORD_MIN_LENGTH`).
- Hashes are never serialized — `CustomerOut` and `AdminUserResponse` exclude them.

### Password reset (customer)

```text
POST /customers/password-reset/request  { email }
    → always 200, identical body whether or not the email exists
    → creates single-use token; earlier unused tokens are invalidated
POST /customers/password-reset/confirm  { token, new_password }
    → validates hash + expiry + unused
    → sets new hash, marks token used, revokes all sessions
```

- Only the **SHA-256 hash** of the token is stored (`password_reset_tokens.token_hash`).
- Default lifetime: `PASSWORD_RESET_TOKEN_MINUTES` (30).
- **Delivery is not implemented yet.** There is no mail provider in the foundation, so
  the raw token is returned in the response **only when `APP_ENV=development`**. In any
  other environment the field is `null` and the token is unreachable until email/SMS
  delivery lands. Do not enable customer-facing reset in production before then.

## 4. Rate limiting

`app/core/rate_limit.py` — fixed window, per client IP (honours `X-Forwarded-For`), per bucket.

| Bucket | Setting | Default |
| --- | --- | --- |
| `auth_login` (customer + admin login) | `AUTH_LOGIN_ATTEMPTS` | 20 / 60s |
| `auth_register` | `AUTH_REGISTER_ATTEMPTS` | 20 / 60s |
| `auth_password_reset` (request + confirm) | `AUTH_PASSWORD_RESET_ATTEMPTS` | 10 / 60s |

Window: `AUTH_RATE_LIMIT_WINDOW_SECONDS`; kill switch: `AUTH_RATE_LIMIT_ENABLED`.
Exceeding a limit returns **429** with `code=rate_limited`.

**Limitation:** counters are in-process. With more than one API instance the effective
limit multiplies by instance count; add an edge limiter or shared store before scaling out.

## 5. Audit events

Recorded via `app/services/audit.py` into `audit_events`:

`auth.login`, `auth.logout`, `auth.password_change`,
`auth.password_reset_requested`, `auth.password_reset_requested_unknown_email`,
`auth.password_reset_completed`, `customer.register`, `customer.profile_update`,
`customer.password_change`, `customer.active`, `customer.disabled`.

Audit rows hold actor type/id and counts only — never tokens, passwords, or hashes.

## 6. Data

| Table | Purpose |
| --- | --- |
| `auth_sessions` | `jti`, actor type/id, issued/expires/revoked timestamps, IP, user agent |
| `password_reset_tokens` | customer FK, token hash, expiry, used-at |

Migration: `b3f1c07d2a45` (on top of `7a2ab4aff0a5`).

## 7. Tests

`backend/tests/test_auth.py` (28 cases) covers registration (including duplicate email and
weak password), login, invalid credentials, disabled accounts, logout and logout-all,
admin logout, the full reset flow plus single-use/expired/invalid-token and no-enumeration
behavior, session revocation on password change, unauthorized requests, both directions of
role isolation, rate limiting (and its kill switch), and audit emission.

`test_admin_keeps_v100_access` and `test_admin_change_password_keeps_caller_session`
guard the V1.00 admin flow.

## 8. Known gaps

- No reset-token delivery channel (see §3).
- No refresh tokens; access token lifetime is `ACCESS_TOKEN_EXPIRE_MINUTES`.
- Tokens are bearer tokens in `localStorage` (V1.00 behavior preserved); moving to
  httpOnly cookies would require CSRF protection and a frontend migration.
- Expired `auth_sessions` rows are never pruned; add a cleanup job when workers land.
- No email verification on registration (deferred per `USER_FLOWS.md` §1).

# NetManager Agent Rules

## Project status

V1.00 is the known-working baseline.

V1.5 is an incremental extension.

## Before changing code

1. Read `docs/v1.5/V1_00_BASELINE.md`.
2. Read the relevant V1.5 specification.
3. Inspect existing implementation.
4. Do not duplicate existing functionality.
5. Do not rewrite working V1.00 functionality without a documented reason.

## Git

Never work directly against an unknown uncommitted state.

Before substantial work:

* inspect `git status`
* inspect recent commits
* create/use the assigned feature branch

After a working milestone:

* run tests
* verify functionality
* commit the changes

Never commit:

* `.env`
* API keys
* passwords
* Paystack secret keys
* Ruijie credentials
* customer secrets

## Architecture

NetManager owns:

* customers
* plans
* subscriptions
* payments
* accounting
* devices
* usage
* notifications
* business rules

Ruijie owns:

* network authentication
* network access
* network clients
* network traffic
* network enforcement

Ruijie interaction must occur through the integration/provider layer.

## Quota enforcement

When quota reaches the configured limit:

1. mark the subscription quota exhausted
2. revoke/disable network access using the verified Ruijie mechanism
3. disconnect active clients where supported
4. record an audit event
5. notify the customer
6. expose renewal/purchase action

## Time expiration

When subscription validity expires:

1. mark subscription expired
2. revoke/disable network access
3. disconnect active clients where supported
4. record an audit event
5. notify customer
6. expose renewal/purchase action

## Payment restoration

Only after payment is confirmed:

1. create/renew subscription
2. provision/reactivate Ruijie access
3. record provisioning result
4. expose credentials/details
5. notify customer

Never restore access merely because a customer submitted a payment claim.

## Quality

Do not hide errors.

Do not silently fall back from live Ruijie synchronization to fake/mock data in production.

Do not claim an integration is working without testing it.

Every new feature requires tests.

## Documentation

Update relevant documentation when behavior or architecture changes.

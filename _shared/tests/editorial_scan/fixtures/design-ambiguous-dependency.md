# Design Document — Certificate Rotation — SCAN-RESOLVE-04

## 1. Overview

The certificate rotation subsystem automatically renews device
certificates before expiry. The rotation controller monitors
certificate validity and triggers renewal workflows.

## 2. Architecture

### 2.1 Rotation Controller

The rotation controller watches device certificates and initiates
renewal 30 days before expiry. It creates a renewal request and
submits it to the certificate authority (CA) integration.

### 2.2 CA Integration

The CA integration issues new certificates using the configured
certificate authority. The integration supports both internal CA
and external CA providers (see Section 2.4 for provider details).

### 2.3 Certificate Store

Renewed certificates are stored in the certificate store alongside
their metadata. The store retains the previous certificate for
rollback purposes.

### 2.4 External CA Providers

External CA providers connect through an adapter layer. Each adapter
implements the CA interface and handles provider-specific
authentication. The enrollment service also uses CA adapters for
initial device certificate issuance.

## 3. Data Model

- `device_id` (UUID) — target device
- `certificate_serial` (string) — serial number of the current cert
- `expiry` (RFC 3339) — certificate expiration timestamp
- `renewal_status` (enum) — pending, in_progress, completed, failed
- `previous_serial` (string) — serial of the replaced certificate,
  retained for rollback

## 4. Interface Changes

- IC-1: `POST /api/v1/certificates/renew` — trigger manual renewal
- IC-2: `GET /api/v1/certificates/{id}/status` — check renewal status
- IC-3: `POST /api/v1/certificates/rollback` — revert to previous
  certificate

## 5. Security

- Renewal requests are authenticated using the device's current
  (still-valid) certificate.
- The CA integration uses a service account with cert-issue
  permissions only.
- Private keys are generated on-device and never transmitted.

## 6. Open Questions

- OQ-1: Should the rotation controller support configurable renewal
  windows per device group, or is a single global window sufficient?
  Impact: Architecture (§2.1), Data Model (§3).

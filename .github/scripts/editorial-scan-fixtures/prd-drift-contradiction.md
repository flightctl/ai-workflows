# Product Requirements Document — SCAN-PILOT-01

## 1. Overview

This document defines the requirements for the fleet enrollment
service, which allows devices to register with the fleet manager and
receive their initial configuration.

## 2. Goals

- G-1: Enable automated device enrollment for the fleet manager
- G-2: Support certificate-based authentication for all enrollments

## 3. Functional Requirements

- FR-1: The fleet controller shall accept enrollment requests over HTTPS.
- FR-2: Each device must present a valid X.509 certificate during
  enrollment. The fleet manager validates the certificate chain against
  a configured CA bundle.
- FR-3: Enrollment responses include a device identifier and an initial
  configuration payload.
- FR-4: The fleet controller shall reject enrollment requests that
  arrive without a valid certificate. Rejected requests return HTTP 403.

## 4. Non-Functional Requirements

- NFR-1: Enrollment latency must remain below 500 ms at the 95th
  percentile under normal load.
- NFR-2: The enrollment service must support up to 10,000 concurrent
  enrollment requests.
- NFR-3: All enrollment traffic must be encrypted with TLS 1.3.

## 5. Constraints

- The fleet manager uses mutual TLS for device authentication.
  Devices that cannot present a client certificate may enroll using a
  one-time token instead, bypassing the certificate requirement in FR-2.
- Enrollment data is stored in the central database. The enrollment
  service does not maintain local state.

## 6. Acceptance Criteria

- AC-1: A device with a valid certificate completes enrollment in under
  500 ms.
- AC-2: A device without a certificate is rejected with HTTP 401.
- AC-3: 10,000 concurrent enrollments complete without errors.

# Product Requirements Document — SCAN-RESOLVE-03

## 1. Overview

This document defines the requirements for the fleet notification
service, which delivers alerts and status updates to fleet operators.

## 2. Goals

- G-1: Deliver real-time alerts to operators when device health
  degrades
- G-2: Support email and SMS notification channels
- G-3: Enable webhook-based notifications for external integrations

## 3. Functional Requirements

- FR-1: The notification service shall send alerts when a device
  health score drops below the configured threshold.
- FR-2: Operators can configure notification preferences per channel
  (email, SMS, webhook).
- FR-3: Email notifications include a summary of the alert with a
  link to the device dashboard.
- FR-4: SMS notifications include a short alert summary and device
  identifier.
- FR-5: Webhook notifications deliver a structured JSON payload to
  the configured endpoint (see FR-3 for email summary format
  reference).
- ~~FR-6:~~ Removed — push notification channel was descoped after
  initial review.

## 4. Non-Functional Requirements

- NFR-1: Alert notifications must be delivered within 30 seconds of
  the triggering event.
- NFR-2: The notification service must support at least 1,000
  concurrent notification deliveries.
- NFR-3: SMS delivery depends on the SMS gateway integration
  described in FR-4.

## 5. Constraints

- The SMS gateway requires a third-party API key configured in the
  deployment environment.
- Webhook endpoints must respond within 10 seconds or the delivery
  is marked as failed and retried up to 3 times.
- Push notification delivery requires device registration tokens
  managed by the mobile platform SDK (see FR-6).

## 6. Acceptance Criteria

- AC-1: An alert triggers email delivery within 30 seconds.
- AC-2: An operator can configure SMS preferences and receive a test
  SMS notification.
- AC-3: A webhook endpoint receives the structured payload within
  30 seconds of the triggering event.
- AC-4: When the SMS gateway is unavailable, the notification service
  falls back to email delivery for affected operators.

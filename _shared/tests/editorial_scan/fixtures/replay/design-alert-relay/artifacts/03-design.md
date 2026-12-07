# Design Document — Alert Relay — FIX-101

## 1. Overview

The alert relay forwards device health alerts from the health
aggregator to operator channels. The notification relay keeps a short
history so operators can review recent alerts.

## 2. Requirements Coverage

- FR-1: The relay accepts alerts from the health aggregator.
- FR-2: The relay delivers each alert to every subscribed operator
  channel.
- FR-3: Operators can list recent alerts for a device.
- ~~FR-4:~~ Removed — manual alert purge was descoped in review round 1.

## 3. Architecture

### 3.1 Relay Service

The relay service consumes alerts from the aggregator queue and fans
them out to channel adapters. Delivery to all subscribed channels
completes within 10 seconds of receipt.

### 3.2 Alert Store

Delivered alerts are stored in Redis for 7 days.

## 4. Acceptance Criteria

- AC-FR2: An alert is delivered to every subscribed channel within 30
  seconds of receipt.
- AC-FR3: Listing recent alerts returns the alerts of the last 7 days.

## 5. Interface Changes

- IC-1: `POST /api/v1/alerts` — accept an alert from the aggregator
- IC-2: `GET /api/v1/devices/{id}/alerts` — list recent alerts
- IC-3: `DELETE /api/v1/alerts/{id}` — purge a stored alert (FR-4)

## 6. Open Questions

None.

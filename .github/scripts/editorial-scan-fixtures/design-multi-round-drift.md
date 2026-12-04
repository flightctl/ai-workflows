# Design Document — Device Health Monitoring — SCAN-PILOT-03

## 1. Overview

The device health monitoring subsystem collects telemetry from managed
devices and surfaces health status through the management API. The
monitoring agent runs on each device and reports metrics to the
central aggregator.

## 2. Architecture

### 2.1 Monitoring Agent

The monitoring agent collects CPU, memory, disk, and network metrics
at a configurable interval (default: 60 seconds). Metrics are batched
and sent to the aggregator via gRPC.

### 2.2 Aggregator Service

The aggregator receives metrics from all device agents, stores them
in TimescaleDB, and exposes a query API. The aggregator deduplicates
metrics using the device identifier and timestamp.

### 2.3 Alerting

The alerting engine evaluates rules against stored metrics. When a
threshold is breached, it sends a notification. Alert rules are
defined in YAML and loaded from a ConfigMap.

The monitoring daemon on each device also performs local threshold
checks and can trigger device-side remediation before the central
alert fires.

## 3. Data Model

- `device_id` (UUID) — unique device identifier
- `timestamp` (RFC 3339) — collection time
- `metrics` (JSON) — key-value metric payload
- `health_score` (float, 0.0–1.0) — computed health rating

## 4. Interface Changes

- IC-1: `GET /api/v1/devices/{id}/health` — returns current health
  status and latest metrics
- IC-2: `POST /api/v1/alerts/rules` — create a new alert rule
- IC-3: `GET /api/v1/devices/{id}/health-history` — returns historical
  health data for a device over a configurable time window

## 5. Non-Functional Requirements

- NFR-1: Metric ingestion must handle 50,000 data points per second.
- NFR-2: Health queries must return within 200ms at p99.
- NFR-3: Metric retention is 90 days. Data older than 30 days is
  downsampled to hourly granularity.

## 6. Security

- Device-to-aggregator traffic uses mTLS.
- Alert rule creation requires the `admin` role.
- Metric data is encrypted at rest in TimescaleDB.

## 7. Open Questions

- OQ-1: Should the health score algorithm be pluggable or fixed?
  Impact: Architecture (§2.2).
- OQ-2: What is the maximum number of alert rules per device?
  Impact: Data model (§3), NFR (§5).

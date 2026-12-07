# Design Document — Log Aggregation Pipeline — SCAN-RESOLVE-02

## 1. Overview

The log aggregation pipeline collects application logs from managed
devices and forwards them to the central log store for analysis.
Each device runs a log collector agent that batches and transmits
log entries.

## 2. Architecture

### 2.1 Log Collector

The log collector agent runs on each device and tails application
log files. Collected entries are batched every 30 seconds and sent
to the aggregation service over gRPC.

### 2.2 Aggregation Service

The aggregation service receives log batches, normalizes timestamps,
and writes entries to the log store. The service deduplicates entries
using a hash of the device ID, timestamp, and message body.

### 2.3 Retention

Log entries are retained for 60 days. Entries older than 60 days are
purged by a nightly cleanup job.

## 3. Data Model

- `device_id` (UUID) — source device identifier
- `timestamp` (RFC 3339) — log entry time
- `level` (enum) — severity: debug, info, warn, error, fatal
- `message` (string) — log message body
- `retention_days` (int) — per-entry retention override (default: 90 days)

## 4. Interface Changes

- IC-1: `POST /api/v1/logs/ingest` — receive a batch of log entries
- IC-2: `GET /api/v1/logs/query` — search logs by device, time range,
  and severity level
- IC-3: `DELETE /api/v1/logs/purge` — manually trigger retention
  cleanup

## 5. Security

- Log collector to aggregation service traffic uses mTLS.
- Log queries require the `log-reader` role.
- The purge endpoint requires the `admin` role.
- Log data is encrypted at rest.

## 6. Non-Functional Requirements

- NFR-1: The aggregation service must handle 100,000 log entries per
  second at peak load.
- NFR-2: Log queries must return within 500 ms at p95.
- NFR-3: Log transmission from device to aggregation must use TLS 1.2
  or higher. The log collector establishes connections using TLS 1.3
  exclusively.

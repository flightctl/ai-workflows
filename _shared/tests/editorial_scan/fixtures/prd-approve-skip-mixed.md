# Product Requirements Document — SCAN-RESOLVE-01

## 1. Overview

This document defines the requirements for the update delivery
service, which distributes firmware updates to managed devices
through the device orchestrator.

## 2. Goals

- G-1: Enable scheduled firmware delivery via the device orchestrator
- G-2: Support rollback for failed updates

## 3. Functional Requirements

- FR-1: The update orchestrator shall queue firmware packages for
  delivery based on a configured schedule.
- FR-2: The device orchestrator validates each firmware package
  signature before applying the update.
- FR-3: If a firmware update fails health checks, the device
  orchestrator initiates an automatic rollback to the prior version.

## 4. Non-Functional Requirements

- NFR-1: Firmware delivery must complete within the maintenance window
  (default: 4 hours).
- NFR-2: The update service must support up to 5,000 concurrent
  deliveries.

## 5. Acceptance Criteria

- AC-1: A signed firmware package is delivered and applied within the
  maintenance window.
- AC-2: An unsigned firmware package is rejected by the device
  orchestrator with a clear error.
- AC-3: A failed update triggers rollback within 5 minutes.

# Architectural Context — FIX-101

## PRD Summary

Synthetic replay fixture. The alert relay forwards device health alerts
to operator channels. No clarifications file is recorded, so there are
no locked decisions.

## Requirements

- FR-1: Accept alerts from the health aggregator.
- FR-2: Deliver each alert to every subscribed operator channel.
- FR-3: Let operators list recent alerts for a device.
- ~~FR-4:~~ Removed — manual alert purge was descoped in review round 1.

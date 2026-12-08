# Testplan — Alert Relay — FIX-101

## Overview

- Total test cases: 4
- Requirements covered: 3 of 3 (FR-1, FR-2, FR-3)
- Interface changes covered: 3 of 3 (IC-1, IC-2, IC-3)

## Test Case Index

| ID | Scenario | IC | Priority |
|----|----------|----|----------|
| TC-FR1-01 | Accept an alert from the aggregator | IC-1 | High |
| TC-FR2-01 | Deliver an alert to every subscribed channel | — | High |
| TC-FR3-01 | List recent alerts for a device | IC-2 | Medium |
| TC-FR3-02 | Purge a stored alert | IC-3 | Low |

## Test Cases

### FR-1

#### TC-FR1-01: Accept an alert from the aggregator

| Interface Change | Priority | Automation |
|------------------|----------|------------|
| IC-1 | High | Automated |

**Steps:** Send a valid alert to `POST /api/v1/alerts`.

**Expected Results:** The relay returns HTTP 202 and queues the alert.

### FR-2

#### TC-FR2-01: Deliver an alert to every subscribed channel

| Interface Change | Priority | Automation |
|------------------|----------|------------|
| — | High | Automated |

**Steps:** Subscribe two channels to a device and raise one alert.

**Expected Results:** Every subscribed channel receives the alert within
30 seconds of receipt.

### FR-3

#### TC-FR3-01: List recent alerts for a device

| Interface Change | Priority | Automation |
|------------------|----------|------------|
| IC-2 | Medium | Automated |

**Steps:** Raise three alerts for one device, then list its alerts.

**Expected Results:** The response lists the three alerts, newest first.

#### TC-FR3-02: Purge a stored alert

| Interface Change | Priority | Automation |
|------------------|----------|------------|
| IC-3 | Low | Manual |

**Steps:** Purge one stored alert with `DELETE /api/v1/alerts/{id}`.

**Expected Results:** The alert no longer appears in the device list.

## Gaps

None.

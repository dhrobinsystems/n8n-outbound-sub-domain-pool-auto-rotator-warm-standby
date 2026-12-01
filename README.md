# Outbound Sub-Domain Pool Auto-Rotator (Warm Standby)

An n8n automation workflow for continuously monitoring outbound sending sub-domains, detecting reputation degradation early, promoting warmed standby sub-domains, remapping active campaign mailboxes while preserving daily send caps, persisting idempotent workflow state, and dispatching structured audit reports and webhook alerts.

> **Default Safety Posture:** This workflow ships with `DRY_RUN=true` and `ALLOW_LIVE_MUTATIONS=false`. Zero external provider mutations occur until live mode is explicitly enabled in both configuration and runtime gates.

---

## Table of Contents

- [Architecture & Workflow Overview](#architecture--workflow-overview)
- [Mermaid Workflow & Failover Diagrams](#mermaid-workflow--failover-diagrams)
- [Node-by-Node Execution Pipeline](#node-by-node-execution-pipeline)
- [Rotation Math, Thresholds & Failover Rules](#rotation-math-thresholds--failover-rules)
- [Configuration & Safety Controls Reference](#configuration--safety-controls-reference)
- [State Persistence, Retries & Rollback Behavior](#state-persistence-retries--rollback-behavior)
- [Importing & Running in n8n](#importing--running-in-n8n)
- [Sample Payloads & Fixtures](#sample-payloads--fixtures)
- [Repository Structure](#repository-structure)
- [Validation & Testing](#validation--testing)
- [Operational Runbook & Troubleshooting](#operational-runbook--troubleshooting)
- [Disclaimer](#disclaimer)

---

## Architecture & Workflow Overview

![Workflow Overview](./assets/workflow-overview.png)

High-volume cold or lifecycle outbound programs typically isolate sender reputation across multiple sub-domains (`out1.<brand>`, `out2.<brand>`) backed by warmed standby sub-domains (`warm1.<brand>`, `warm2.<brand>`). If a primary sub-domain crosses spam complaint or hard bounce thresholds, keeping traffic on it accelerates blocklisting; conversely, rotating blindly on low-volume noise causes unnecessary churn.

This workflow implements a deterministic, guardrailed control loop:

1. **Triggering:** Runs automatically every **30 minutes** via `Schedule Health Check (30m)` or on demand via `Manual Rotation Webhook` (`POST /outbound-subdomain-pool-rotator`).
2. **Configuration & Pool Normalization:** Merges environment variables (`$env`) with optional webhook/input overrides, applies safe defaults, and loads either `incomingBody.domainPool` or the built-in test fixture.
3. **Telemetry Ingestion & Rate Calculation:** Normalizes domain records and mailbox mappings, optionally fetches live pool telemetry from `${campaignApiBaseUrl}/domains/pool-health` when `providerType === 'live_api'`, and computes 24-hour spam and bounce percentages.
4. **Validation & Failover Planning:** Checks schema and metric integrity, enforces a minimum sample size (`minSampleSize`), flags degraded `active_primary` sub-domains, ranks eligible `warm_standby` candidates by `warmupScore`, and computes mailbox/campaign remappings.
5. **Execution or Dry-Run Simulation:** Simulates rotations (`SIMULATED_DRY_RUN`) with rollback snapshots by default, or executes rotations with exponential backoff retries when `dryRun === false` and `allowLiveMutations === true`.
6. **Idempotent State & Audit Reporting:** Persists `lastRotationState` in workflow static data (`$getWorkflowStaticData('global')`), calculates protected daily send capacity, and dispatches Slack and/or generic webhook alerts when actionable events occur.

---

## Mermaid Workflow & Failover Diagrams

### End-to-End n8n Execution Flow

```mermaid
flowchart TD
    A["Schedule Health Check (30m)"] --> C["Normalize Config & Pool Input"]
    B["Manual Rotation Webhook\nPOST /outbound-subdomain-pool-rotator"] --> C
    C --> D["Fetch Sub-Domain Pool Telemetry\n(Fixture / Payload or Live API)"]
    D --> E["Evaluate Health & Plan Failover\n(Rates, Sample Gate, Standby Match)"]
    E --> F{"Validation Passed?\nhasValidationErrors == false"}
    F -- "False (Errors Found)" --> G["Format Validation Abort\nABORTED_VALIDATION_FAILED"]
    F -- "True (Valid Pool)" --> H{"Effective Mode"}
    H -- "DRY_RUN or !ALLOW_LIVE_MUTATIONS" --> I["Simulate Rotation\nSIMULATED_DRY_RUN + Rollback Snapshot"]
    H -- "LIVE_MUTATION" --> J["Execute Failover Rotation\nExponential Backoff Retries"]
    I --> K["Update State & Build Audit Report\n($getWorkflowStaticData('global'))"]
    J --> K
    K --> L{"Actionable Events?\nRotations / Unfulfilled / Failures"}
    L -- "Yes" --> M["Dispatch Audit & Alert Webhooks\n(Slack & Generic Webhook)"]
    L -- "No" --> N["Return Summary Report"]
    M --> N
```

### Degraded Primary to Warm-Standby Failover Sequence

```mermaid
sequenceDiagram
    autonumber
    participant T as Trigger (Schedule / Webhook)
    participant N as Normalize & Telemetry Nodes
    participant P as Failover Planner
    participant X as Rotation Executor
    participant S as Workflow Static State & Alerts

    T->>N: Invoke run with env + optional payload overrides
    N->>N: Compute spamRatePct & bounceRatePct (24h window)
    N->>P: Pass normalized domains & mailbox mappings
    P->>P: Filter active_primary with sentCount24h >= minSampleSize
    P->>P: Pair degraded domains with highest warmupScore warm_standby
    P->>X: Emit rotationPlans (mailbox remaps + preserved caps)
    alt DRY_RUN = true or ALLOW_LIVE_MUTATIONS = false
        X->>S: Record SIMULATED_DRY_RUN + rollbackSnapshot
    else LIVE_MUTATION enabled
        X->>X: Retry POST /domains/failover-rotate with backoff
        X->>S: Record APPLIED_LIVE or failedRotations
    end
    S->>S: Persist lastRotationState & notify Slack/Webhook if needed
```

---

## Node-by-Node Execution Pipeline

| Node Name | Type | Role in Workflow |
| --- | --- | --- |
| `Sticky Note: Architecture & Safe Defaults` | `stickyNote` | Documents default safety posture, triggers, thresholds, and rotation behavior on the canvas. |
| `Schedule Health Check (30m)` | `scheduleTrigger` | Fires every 30 minutes to evaluate sub-domain pool health continuously. |
| `Manual Rotation Webhook` | `webhook` | Accepts `POST` requests at `outbound-subdomain-pool-rotator` for on-demand runs or fixture testing. |
| `Normalize Config & Pool Input` | `code` | Parses booleans/numbers safely, resolves `DRY_RUN` and `ALLOW_LIVE_MUTATIONS`, builds `runId`, loads `domainPool` fallback, and reads prior `staticData.lastRotationState`. |
| `Fetch Sub-Domain Pool Telemetry` | `code` | Normalizes domain & mailbox fields, calculates `spamRatePct` and `bounceRatePct`, and optionally queries `${campaignApiBaseUrl}/domains/pool-health` in `live_api` mode. |
| `Evaluate Health & Plan Failover` | `code` | Validates pool data, classifies domain health decisions, matches degraded primaries to top-scoring `warm_standby` domains, and maps mailboxes + campaigns + daily caps. |
| `Validation Passed?` | `if` | Branches on `$json.hasValidationErrors` (`false` proceeds to `Apply Rotation & Mailbox Remapping`; `true` routes to `Format Validation Abort`). |
| `Format Validation Abort` | `code` | Emits a clean `ABORTED_VALIDATION_FAILED` report listing `validationErrors` and `warnings` without mutating state or external systems. |
| `Apply Rotation & Mailbox Remapping` | `code` | Runs dry-run simulation or live failover calls (`POST /domains/failover-rotate`) with bounded exponential backoff retries and failure/rollback tracking. |
| `Update State & Build Audit Report` | `code` | Updates `staticData.lastRotationState` idempotently and compiles `summaryReport` (`metricsSummary`, `appliedRotations`, `unfulfilledDegradations`, `failedRotations`, `persistedState`). |
| `Dispatch Audit & Alert Webhooks` | `code` | Sends formatted Slack text and/or JSON audit payloads to `slackWebhookUrl` and `alertWebhookUrl` when rotations occur, degradations are unfulfilled, or rotations fail. |

---

## Rotation Math, Thresholds & Failover Rules

### Rate Calculations

For each sub-domain with 24-hour send volume $S = \text{sentCount24h}$, spam complaints $C = \text{spamComplaints24h}$, and hard bounces $B = \text{hardBounces24h}$:

$$\text{spamRatePct} = \begin{cases} \text{round}\left(\frac{C}{S} \times 100,\; 4\right) & \text{if } S > 0 \\ 0 & \text{if } S \le 0 \end{cases}$$

$$\text{bounceRatePct} = \begin{cases} \text{round}\left(\frac{B}{S} \times 100,\; 4\right) & \text{if } S > 0 \\ 0 & \text{if } S \le 0 \end{cases}$$

### Health Classification Logic

1. **Sample Floor Gate:** `sampleSufficient = sentCount24h >= minSampleSize` (default `250`). An `active_primary` domain with fewer than `minSampleSize` sends in 24 hours is classified as `insufficient_sample` and is **not** rotated.
2. **Degradation Trigger:** An `active_primary` domain is marked `isDegraded = true` (`healthDecision = 'breach_threshold'`) when `sampleSufficient` is true and either:
   - `spamRatePct >= spamThresholdPct` (default `0.3%`), or
   - `bounceRatePct >= bounceThresholdPct` (default `2.0%`).
3. **Standby Eligibility & Ranking:** Domains with `role === 'warm_standby'` are marked `standby_ready` only when `status === 'warmed_ready'`, `spamRatePct < spamThresholdPct`, and `bounceRatePct < bounceThresholdPct`. Eligible standbys are sorted descending by `warmupScore` (default `95` for standby domains if omitted).
4. **Rotation Cap & Unfulfilled Handling:** Up to `maxRotationsPerRun` (default `3`) degraded primaries are paired one-to-one with unused `standby_ready` domains. If no ready standby remains for a degraded primary, it is recorded in `unfulfilledDegradations` rather than silently dropping the alert.

### Mailbox Remapping & Volume Cap Preservation

* Each source mailbox on a degraded domain is mapped to a target mailbox on the promoted standby domain (`sourceMailboxId` $\rightarrow$ `targetMailboxId`, `sourceAddress` $\rightarrow$ `targetAddress` on `@<promotedStandbyDomain>`).
* `activeCampaigns` from the source mailbox are carried over in `reassignedCampaigns` so campaign continuity is preserved.
* When `preserveDailyVolumeCap` is `true` (default), both mailbox and domain daily send caps use $\max(\text{sourceCap}, \text{targetCap})$ so daily sending capacity is not accidentally throttled during failover.

---

## Configuration & Safety Controls Reference

Configuration can be supplied via environment variables (`$env`) or overridden per execution in the incoming JSON payload (for example, in a `Manual Rotation Webhook` body).

| Environment Variable | Payload Field | Default | Type | Purpose |
| --- | --- | --- | --- | --- |
| `DRY_RUN` | `dryRun` | `true` | boolean | When `true`, skips live mutations and records `SIMULATED_DRY_RUN`. |
| `ALLOW_LIVE_MUTATIONS` | `allowLiveMutations` | `false` | boolean | Master safety switch. Effective mode is `LIVE_MUTATION` **only** when `!dryRun && allowLiveMutations`. |
| `QUARANTINE_DEGRADED_DOMAIN` | `quarantineDegradedDomain` | `true` | boolean | Passed as `quarantineSource` during `live_api` failover requests. |
| `PRESERVE_DAILY_VOLUME_CAP` | `preserveDailyVolumeCap` | `true` | boolean | Preserves higher send caps when mapping mailboxes/domains. |
| `SPAM_COMPLAINT_THRESHOLD_PCT` | `spamThresholdPct` | `0.3` | number | Spam rate threshold (`%`) for primary degradation. |
| `HARD_BOUNCE_THRESHOLD_PCT` | `bounceThresholdPct` | `2.0` | number | Hard bounce rate threshold (`%`) for primary degradation. |
| `MIN_SEND_SAMPLE_SIZE` | `minSampleSize` | `250` | number | Minimum `sentCount24h` required before threshold evaluation. |
| `MAX_ROTATIONS_PER_RUN` | `maxRotationsPerRun` | `3` | number | Maximum number of rotations planned in a single run. |
| `RETRY_MAX_ATTEMPTS` | `retryMaxAttempts` | `4` | number | Max retry attempts per rotation execution step. |
| `RETRY_BASE_DELAY_MS` | `retryBaseDelayMs` | `1000` | number | Base delay in ms for exponential backoff between retries. |
| `CAMPAIGN_PROVIDER_TYPE` | `providerType` | `'mock'` | string | `'mock'` for local/simulated runs; `'live_api'` to call external endpoints. |
| `CAMPAIGN_API_BASE_URL` | `campaignApiBaseUrl` | `'https://api.outbound-provider.example/v1'` | string | Base URL for `GET /domains/pool-health` and `POST /domains/failover-rotate`. |
| `CAMPAIGN_API_KEY` | — | `'YOUR_CAMPAIGN_API_KEY'` | string | Bearer token used when `providerType === 'live_api'`. |
| `ALERT_WEBHOOK_URL` | — | `''` | string | Optional URL receiving the full JSON `summaryReport` on actionable runs. |
| `SLACK_WEBHOOK_URL` | — | `''` | string | Optional Slack incoming webhook URL receiving a summary message. |

---

## State Persistence, Retries & Rollback Behavior

* **Workflow Static Data (`$getWorkflowStaticData('global')`):** Stores `lastRotationState` (`lastRunId`, `lastRunAt`, `lastEffectiveMode`, `rotationsExecutedTotal`, and `activeDomainAssignments` keyed by `degradedDomain`).
* **Bounded Exponential Backoff:** In `LIVE_MUTATION` mode, failed attempts wait $\min(\text{retryBaseDelayMs} \times 2^{\text{attempt}-1},\; 8000)\text{ ms}$ up to `retryMaxAttempts`.
* **Dry-Run Rollback Snapshot & Live Failure Tracking:**
  * Dry-run entries attach a `rollbackSnapshot` showing how to restore the source domain, demote the standby domain, and re-attach original mailboxes/campaigns.
  * Live execution failures are captured in `failedRotations` with `error`, `attemptsUsed`, and `rollbackExecutedSteps` so operators can inspect partial progress and trigger remediation.

---

## Importing & Running in n8n

1. In n8n, open **Workflows** $\rightarrow$ **Import from File** (or paste the workflow JSON directly into the canvas).
2. Confirm all nodes connect cleanly from the triggers through `Normalize Config & Pool Input`, `Fetch Sub-Domain Pool Telemetry`, `Evaluate Health & Plan Failover`, `Validation Passed?`, `Apply Rotation & Mailbox Remapping`, `Update State & Build Audit Report`, and `Dispatch Audit & Alert Webhooks`.
3. Keep `DRY_RUN=true` and `ALLOW_LIVE_MUTATIONS=false` for initial verification.
4. Trigger the workflow manually or send a `POST` request to the webhook path `/outbound-subdomain-pool-rotator` and review the final output JSON.

---

## Sample Payloads & Fixtures

The repository includes two ready-to-use test fixtures under `fixtures/`:

* `fixtures/sample-pool-degraded.json` — Contains `out1.example.invalid` (`7 / 1420 = 0.493%` spam and `34 / 1420 = 2.3944%` bounce, exceeding both `0.3%` and `2.0%` thresholds) alongside healthy `out2.example.invalid` and standby domains `warm1.example.invalid` (`warmupScore: 98`) and `warm2.example.invalid` (`warmupScore: 96`).
* `fixtures/sample-pool-healthy.json` — Contains `out1.example.invalid` (`1 / 1200 = 0.0833%` spam and `10 / 1200 = 0.8333%` bounce) and `warm1.example.invalid`, resulting in zero rotations.

---

## Repository Structure

```text
.
├── .env.example
├── .gitignore
├── DISCLAIMER.md
├── LICENSE
├── README.md
├── n8n-outbound-sub-domain-pool-auto-rotator-warm-standby.json
├── config/
│   └── rotation-policy.json
├── fixtures/
│   ├── sample-pool-degraded.json
│   └── sample-pool-healthy.json
├── scripts/
│   └── validate_workflow.py
└── tests/
    └── test_rotation_logic.py
```

---

## Validation & Testing

Run the structure validator and unit test suite locally with Python 3:

```bash
python3 scripts/validate_workflow.py
python3 -m unittest discover -s tests -v
```

---

## Operational Runbook & Troubleshooting

* **`$env` is empty inside n8n Code nodes:** Newer self-hosted n8n versions may block or restrict `$env` access depending on `N8N_BLOCK_ENV_ACCESS_IN_NODE` and environment allowlists. Either allow the required variables in your n8n runtime config or pass configuration fields directly in the webhook payload.
* **Degraded domain is not rotating:** Check that `role` is `'active_primary'`, `sentCount24h >= minSampleSize` (default `250`), and either `spamRatePct >= spamThresholdPct` or `bounceRatePct >= bounceThresholdPct`.
* **Degraded domain appears in `unfulfilledDegradations`:** Verify there is at least one domain with `role === 'warm_standby'`, `status === 'warmed_ready'`, and rates below both thresholds, and that `maxRotationsPerRun` has not already been reached.
* **No alerts sent to Slack/Webhook:** Alerts only fire when `rotationsAppliedOrSimulated > 0`, `unfulfilledDegradations > 0`, or `failedRotations > 0`, and when `slackWebhookUrl` / `alertWebhookUrl` are non-empty.

---

## Disclaimer

This software, workflow configuration, sample data, fixtures, scripts, and documentation are provided **"as is"** and **"as available"**, without warranty of any kind, express or implied, including but not limited to the implied warranties of merchantability, fitness for a particular purpose, title, and non-infringement.

### Operational & Deliverability Risk

* **No guarantee of inbox placement or reputation recovery:** Automatically rotating sub-domains, promoting warm-standby domains, quarantining degraded domains, or remapping mailboxes does not guarantee inbox delivery, spam-folder avoidance, sender reputation recovery, or acceptance by receiving mailbox providers (such as Gmail, Microsoft/Outlook, Yahoo, or enterprise mail gateways).
* **Impact of live mutations:** Enabling live execution (`DRY_RUN=false` and `ALLOW_LIVE_MUTATIONS=true`) or configuring `CAMPAIGN_PROVIDER_TYPE=live_api` can alter active campaign routing, mailbox assignments, sending caps, and domain statuses in connected systems. Always validate changes in `DRY_RUN` mode with representative fixtures and confirm rollback procedures before enabling live mutations in production.
* **Legal, regulatory, and provider compliance:** Nothing in this workflow or documentation constitutes legal, regulatory, or compliance advice regarding commercial email or messaging laws (including CAN-SPAM, GDPR, CASL, or other applicable jurisdictions). You are solely responsible for recipient consent, list hygiene, authentication records (SPF, DKIM, DMARC), unsubscribe handling, and adherence to your email service provider's acceptable use policies.

### Limitation of Liability

To the maximum extent permitted by applicable law, in no event shall the authors, maintainers, or contributors be liable for any direct, indirect, incidental, special, consequential, or punitive damages, or any loss of profits, revenue, data, goodwill, or sender reputation, or any account suspension or throttling, arising out of or relating to the use, inability to use, or execution of this workflow.

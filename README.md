# Outbound Sub-Domain Pool Auto-Rotator (Warm Standby)

An n8n automation workflow for monitoring outbound sending sub-domains, detecting reputation degradation early, promoting warmed standby sub-domains, remapping campaign mailboxes while preserving daily send caps, persisting idempotent workflow state, and dispatching structured audit reports and webhook alerts.

> **Default Safety Posture:** This workflow ships with `DRY_RUN=true` and `ALLOW_LIVE_MUTATIONS=false`. No external provider mutations occur until live mode is explicitly enabled.

---

## Architecture & Workflow Overview

![Workflow Overview](./assets/workflow-overview.png)

The workflow runs on a **30-minute scheduled health check** (`Schedule Health Check (30m)`) or via **manual HTTP webhook dispatch** (`Manual Rotation Webhook`) at `/outbound-subdomain-pool-rotator`.

### Pipeline Stages

1. **Normalize Config & Pool Input (`Normalize Config & Pool Input`)**
   - Reads configuration overrides from the incoming payload or workflow environment (`$env`) with safe boolean/numeric parsing.
   - Loads a domain pool from `incomingBody.domainPool` or falls back to a built-in test fixture (`out1.example.invalid`, `out2.example.invalid`, `warm1.example.invalid`, `warm2.example.invalid`).
   - Restores prior rotation state from `$getWorkflowStaticData('global')`.

2. **Fetch Sub-Domain Pool Telemetry (`Fetch Sub-Domain Pool Telemetry`)**
   - Normalizes domain identifiers, parent domains, roles (`active_primary` vs. `warm_standby`), statuses, 24-hour send/complaint/bounce counts, warmup scores, and mailbox campaign mappings.
   - Calculates `spamRatePct` and `bounceRatePct` over `sentCount24h`.
   - When `providerType` is `live_api` and a valid API key is present, queries `${campaignApiBaseUrl}/domains/pool-health` with error fallback to the input pool.

3. **Evaluate Health & Plan Failover (`Evaluate Health & Plan Failover`)**
   - Validates domain identifiers and non-negative metric counts.
   - Enforces a minimum 24-hour send sample size (`minSampleSize`, default `250`) before flagging degradation.
   - Flags `active_primary` domains where `spamRatePct >= spamThresholdPct` (default `0.30%`) or `bounceRatePct >= bounceThresholdPct` (default `2.00%`).
   - Selects eligible `warm_standby` domains (`status === 'warmed_ready'` and healthy rates) sorted highest-first by `warmupScore`, up to `maxRotationsPerRun`.
   - Builds mailbox remappings that preserve `activeCampaigns` and optionally preserve the higher daily send cap (`preserveDailyVolumeCap`).

4. **Validation Guard & Abort Path (`Validation Passed?` / `Format Validation Abort`)**
   - Routes valid evaluations to rotation execution and formats a structured `ABORTED_VALIDATION_FAILED` payload if schema validation fails.

5. **Apply Rotation & Mailbox Remapping (`Apply Rotation & Mailbox Remapping`)**
   - In `DRY_RUN` mode (`dryRun === true` or `allowLiveMutations === false`), simulates rotations with `SIMULATED_DRY_RUN` status and includes a `rollbackSnapshot`.
   - In `LIVE_MUTATION` mode, executes failover with bounded exponential backoff retries (`retryMaxAttempts`, `retryBaseDelayMs`) and posts to `${campaignApiBaseUrl}/domains/failover-rotate` when `providerType === 'live_api'`.

6. **Update State & Build Audit Report (`Update State & Build Audit Report`)**
   - Updates `staticData.lastRotationState` idempotently (`lastRunId`, `lastRunAt`, `rotationsExecutedTotal`, `activeDomainAssignments`).
   - Computes summary metrics including `dailySendCapacityProtected` across active primary domains.

7. **Dispatch Audit & Alert Webhooks (`Dispatch Audit & Alert Webhooks`)**
   - Sends notifications to `slackWebhookUrl` and/or `alertWebhookUrl` when rotations occur, degradations go unfulfilled, or rotations fail.

---

## Default Thresholds & Safety Controls

| Setting / Env Var | Payload Key | Default | Description |
| :--- | :--- | :--- | :--- |
| `DRY_RUN` | `dryRun` | `true` | Simulates rotations without external mutations when `true`. |
| `ALLOW_LIVE_MUTATIONS` | `allowLiveMutations` | `false` | Master lock required alongside `dryRun: false` for live changes. |
| `QUARANTINE_DEGRADED_DOMAIN` | `quarantineDegradedDomain` | `true` | Marks degraded source domains for quarantine during failover. |
| `PRESERVE_DAILY_VOLUME_CAP` | `preserveDailyVolumeCap` | `true` | Retains `Math.max(sourceCap, targetCap)` for domain and mailbox caps. |
| `SPAM_COMPLAINT_THRESHOLD_PCT` | `spamThresholdPct` | `0.3` | Spam complaint rate threshold (`%`) triggering failover. |
| `HARD_BOUNCE_THRESHOLD_PCT` | `bounceThresholdPct` | `2.0` | Hard bounce rate threshold (`%`) triggering failover. |
| `MIN_SEND_SAMPLE_SIZE` | `minSampleSize` | `250` | Minimum 24h sends required before evaluating degradation. |
| `MAX_ROTATIONS_PER_RUN` | `maxRotationsPerRun` | `3` | Maximum number of primary-to-standby failovers per execution. |
| `RETRY_MAX_ATTEMPTS` | `retryMaxAttempts` | `4` | Maximum retry attempts per rotation step. |
| `RETRY_BASE_DELAY_MS` | `retryBaseDelayMs` | `1000` | Initial backoff delay in milliseconds (`1000 * 2^(attempt - 1)`, capped at `8000ms`). |
| `CAMPAIGN_PROVIDER_TYPE` | `providerType` | `mock` | Set to `live_api` to call external health and failover endpoints. |
| `CAMPAIGN_API_BASE_URL` | `campaignApiBaseUrl` | `https://api.outbound-provider.example/v1` | Base URL for provider health and failover endpoints. |
| `CAMPAIGN_API_KEY` | — | `YOUR_CAMPAIGN_API_KEY` | Bearer token for `live_api` mode. |
| `ALERT_WEBHOOK_URL` | — | `""` | Optional JSON webhook endpoint for audit/alert payloads. |
| `SLACK_WEBHOOK_URL` | — | `""` | Optional Slack incoming webhook URL for run summaries. |

---

## Importing & Running in n8n

1. Open your n8n instance and go to **Workflows** -> **Import from File** (or **Import from URL / Paste JSON**).
2. Select `n8n-outbound-sub-domain-pool-auto-rotator-warm-standby.json`.
3. Configure any environment variables (see `.env.example`) or pass overrides in a manual webhook payload.
4. Click **Execute Workflow** to run a safe `DRY_RUN` test against the default or fixture pool and inspect the final `Dispatch Audit & Alert Webhooks` output.

### Sample Manual Webhook Payload

```json
{
  "dryRun": true,
  "allowLiveMutations": false,
  "providerType": "mock",
  "domainPool": [
    {
      "domain": "out1.example.invalid",
      "parentDomain": "example.invalid",
      "role": "active_primary",
      "status": "healthy",
      "dailySendCap": 1500,
      "sentCount24h": 1420,
      "spamComplaints24h": 7,
      "hardBounces24h": 34,
      "mailboxes": [
        {
          "id": "mb_101",
          "address": "alex@out1.example.invalid",
          "activeCampaigns": ["cmp_q4_saas_na"],
          "dailyCap": 1500
        }
      ]
    },
    {
      "domain": "warm1.example.invalid",
      "parentDomain": "example.invalid",
      "role": "warm_standby",
      "status": "warmed_ready",
      "dailySendCap": 1500,
      "sentCount24h": 120,
      "spamComplaints24h": 0,
      "hardBounces24h": 1,
      "warmupScore": 98,
      "mailboxes": [
        {
          "id": "mb_301",
          "address": "alex@warm1.example.invalid",
          "activeCampaigns": [],
          "dailyCap": 1500
        }
      ]
    }
  ]
}
```

---

## Repository Structure

- `n8n-outbound-sub-domain-pool-auto-rotator-warm-standby.json` — Complete n8n workflow definition.
- `config/rotation-policy.json` — Reference policy defaults, thresholds, standby ranking rules, and retry configuration.
- `fixtures/sample-pool-degraded.json` — Sample pool fixture triggering a warm-standby rotation.
- `fixtures/sample-pool-healthy.json` — Sample pool fixture where all domains are healthy.
- `scripts/validate_workflow.py` — Validates workflow JSON structure, connection graph, policy file, and fixtures.
- `tests/test_rotation_logic.py` — Unit tests verifying degradation math against sample fixtures.
- `.env.example` — Template for environment variables.
- `LICENSE` — MIT License.

---

## Validation & Testing

Run the workflow validator and unit tests locally with Python 3:

```bash
python3 scripts/validate_workflow.py
python3 -m unittest discover -s tests -v
```

---

## Operational Notes & Troubleshooting

- **Environment variables in self-hosted n8n:** If `$env` returns empty values in a Code node, check `N8N_BLOCK_ENV_ACCESS_IN_NODE` in your n8n environment configuration or pass runtime flags in the webhook body.
- **No rotation triggered:** Verify `sentCount24h >= MIN_SEND_SAMPLE_SIZE` (`250` by default) and that `role` is `"active_primary"`. Domains below the sample floor are marked `insufficient_sample`.
- **Degraded domain left unfulfilled:** Ensure at least one domain has `"role": "warm_standby"`, `"status": "warmed_ready"`, and spam/bounce rates below threshold.

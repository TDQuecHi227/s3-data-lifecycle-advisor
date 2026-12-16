---
title: "Testing & Validation"
date: 2026-12-16
weight: 6
chapter: false
pre: " <b> 5.6. </b> "
---

#### Automated suites

| Suite | Folder | What it proves |
|---|---|---|
| Unit | `tests/unit/` | Decision policy, lifecycle merge, handlers, CDK stacks, cleanup script, metrics |
| Integration | `tests/integration/` | Fixture evidence → Rule Engine → fake Bedrock → schema validator → report JSON; report is schema-valid and encrypted (AES256) |
| Security | `tests/security/` | Prompt injection is redacted, buckets outside the allow-list are rejected, malformed or extra-field model output becomes `NEEDS_REVIEW`, Object Lock / Legal Hold and lifecycle conflicts never produce `RECOMMEND`, **zero mutation API calls** |
| Failure | `tests/failure/` | Stale inventory (> 48 h), Athena timeout and failed query, Bedrock throttling, malformed Bedrock JSON |

```powershell
python -m pytest -q
```

At the time of writing, 57 tests pass. `tests/unit/test_tv2_data_analytics.py` additionally needs `pyarrow` installed.

#### Continuous integration (`buildspec.yml`)

AWS CodeBuild runs, in order: `python -m compileall`, JSON syntax checks for `schemas/`, `lifecycle/` and `workflows/`, `pytest` with a JUnit report, and `cdk synth`.

#### Observability

Each Lambda emits CloudWatch custom metrics (Embedded Metric Format) in the namespace `S3DataLifecycleAdvisor`: `ScansStarted`, `ScansSucceeded`, `ScansFailed`, `InventoryStaleCount`, `RecommendationsGenerated`, `RecommendationsEscalated`, `AdvisorSchemaFailures`, `AthenaQueryFailures`, `BedrockThrottles`, `LifecycleConflictsDetected`. Deploy the dashboard with:

```powershell
cdk deploy ObservabilityStack
```

{{% notice note %}}
`ScansFailed` counts failed Lambda attempts, retries included. For true scan-level results use the Step Functions executions graph on the same dashboard.
{{% /notice %}}

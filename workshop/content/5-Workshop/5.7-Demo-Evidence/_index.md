---
title: "AWS Console Evidence & Demo"
date: 2026-12-16
weight: 7
chapter: false
pre: " <b> 5.7. </b> "
---

#### Run all six scenarios

```powershell
python scripts/run_demo_scenarios.py --profile tv5
```

| # | Scenario | Result on AWS |
|---|---|---|
| 1 | Eligible candidate under `reports/old/` | `RECOMMEND` STANDARD_IA |
| 2 | Small object (4 KB, below 128 KiB) | `REJECT` |
| 3 | Object Lock / Legal Hold (`archive/legal.zip`) | `ESCALATE` |
| 4 | Lifecycle conflict (Standard-IA at 30 days vs Glacier at 10 days) | `ESCALATE` with `TRANSITION_CONFLICT` |
| 5 | Inventory older than 48 hours | `STALE` → stale report |
| 6 | Production safety and email | Source bucket unchanged, no lifecycle rule written, SNS delivered |

#### AWS Console evidence

Step Functions execution graph, `RECOMMEND` branch:

![RECOMMEND graph](/images/5-Workshop/5.7-Demo-Evidence/part3-sfn-recommend-graph.jpg)

Step Functions execution graph, `ESCALATE` and `STALE` branches:

![ESCALATE and STALE graph](/images/5-Workshop/5.7-Demo-Evidence/part3-sfn-escalate-stale-graph.jpg)

Report written to the Report bucket under `reports/<scan_id>/`:

![Report bucket](/images/5-Workshop/5.7-Demo-Evidence/part3-s3-report-bucket.jpg)

Email received from Amazon SNS (risk and `Approval: REQUIRED`):

![SNS email](/images/5-Workshop/5.7-Demo-Evidence/part3-sns-email-received.jpg)

CloudWatch Logs of the Bedrock Advisor Lambda:

![Bedrock logs](/images/5-Workshop/5.7-Demo-Evidence/part3-cloudwatch-bedrock-logs.jpg)

CloudWatch dashboard `S3DataLifecycleAdvisor` after the demo run (5 scans started and succeeded, 1 stale inventory, 11 recommendations generated):

![CloudWatch dashboard](/images/5-Workshop/5.7-Demo-Evidence/cloudwatch-dashboard.png)

#### Proof that nothing is deleted

After the run the script checks that the source bucket still holds exactly the same objects and still has no lifecycle configuration. The advisor writes only under `ReportBucket/reports/`.

#### Demo video

{{< youtube 9Z3VbvDi7l0 >}}

If the player does not load, watch it on YouTube: <https://youtu.be/9Z3VbvDi7l0>.

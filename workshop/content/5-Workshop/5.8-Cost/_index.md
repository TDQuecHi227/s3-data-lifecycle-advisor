---
title: "Cost Estimation & Optimization"
date: 2026-12-16
weight: 8
chapter: false
pre: " <b> 5.8. </b> "
---

#### Estimate

Source: [AWS Pricing Calculator (`us-east-1`)](https://calculator.aws/#/estimate?id=01a72a395b70f2b5198ba5046a89a0dafbb3db3b), about 100 scans per month. This is the same estimate as in the Proposal.

| Service | Monthly usage | USD / month |
|---|---|---:|
| Amazon S3 (4 buckets) | 10 GB Standard, 1,000 PUT/LIST, 5,000 GET | 0.24 |
| Amazon Athena | 100 queries, about 1 GB scanned (Parquet) | 0.00 |
| AWS Lambda | 1,000 requests, 256 MB, 2 s | 0.00 (Free Tier) |
| AWS Step Functions | 1,200 transitions | 0.00 (Free Tier) |
| Amazon Bedrock | about 1,000 input + 500 output tokens per scan | 0.32 |
| Amazon SNS | 100 email notifications | 0.00 |
| **Total** | Upfront $0.00 | **0.56 (12 months: 6.72)** |

{{% notice note %}}
`Ergo-1.0` was not listed in the Pricing Calculator at estimate time, so an Amazon Nova text model was used as the token-price reference. Amazon CloudWatch custom metrics and the dashboard are not in this estimate; see the note below.
{{% /notice %}}

#### Optimization measures already in the design

1. **Parquet inventory + selective `WHERE` filters** keep Athena bytes scanned near 1 GB per month. Queries never use `SELECT *`.
2. **30-day expiration** on `InventoryBucket` and `QueryResultsBucket` stops analytics data from accumulating.
3. **Summaries only to Bedrock:** a few hundred tokens of aggregated JSON per scan, `temperature=0.0`, never raw CSV.
4. **Scoped Storage Class Analysis** by prefix (`reports/`) and tag (`data-class=archive`) instead of the whole bucket.
5. **Serverless pay-per-use:** no idle compute; the weekly schedule is off by default (`ScheduleState=DISABLED`) until you want it.
6. **Stale inventory short-circuit:** a `STALE` run skips Athena and Bedrock entirely.

#### Extra best practices

- Set an **AWS Budgets** alert (for example 5 USD per month) on the demo account.
- Set CloudWatch Logs retention (two weeks is used for Step Functions) and avoid keeping debug logs indefinitely.
- Run the [clean-up](../5.9-cleanup/) after the demo; all buckets are retained by design and keep costing storage until emptied.
- Custom metrics are billed per metric after the free tier. The 10 advisor metrics use no dimensions, which keeps the metric count low.

#### Why it pays off

The advisor costs well under one dollar per month. A single correct recommendation on a terabyte-scale bucket, for example moving rarely used data from `STANDARD` to `STANDARD_IA`, saves far more than that.

---
title: "S3 Data Lifecycle Advisor"
date: 2026-12-16
weight: 1
chapter: false
---

# S3 Data Lifecycle Advisor with Amazon Bedrock

**Team `5ChangLinhNguLam`** - First Cloud AI Journey (FCAJ), December 2026 - Region `us-east-1`

A read-only, human-in-the-loop advisor that analyzes Amazon S3 inventory, access evidence and existing lifecycle rules, and recommends cost-effective Storage Classes and Lifecycle policies. A deterministic Rule Engine makes the safety decisions; Amazon Bedrock only explains them. The system never deletes objects and never writes a Lifecycle configuration to production.

![Architecture](/images/2-Proposal/architecture.png)

### Team

| Member | Role |
|---|---|
| Trần Đào Quốc Huy | Team Lead / Cloud Architect, IaC & Proposal |
| Nguyễn Vũ Quân | Data & Analytics Engineer |
| Lê Vĩnh Thụy | Backend / Rule Engine |
| Nguyễn Đình Huy | AI & Workflow Engineer |
| Dương Minh Tâm | FinOps, QA & Workshop Integrator |

### Where to start

- **[Proposal](2-proposal/)** - problem, solution, architecture, plan, cost and risks.
- **[Blogs](3-blogsposted/)** - technical posts shared with the AWS Study Group community.
- **[Workshop](5-workshop/)** - step-by-step labs, testing, demo evidence, cost and clean-up.
- **Source code:** [github.com/TDQuecHi227/s3-data-lifecycle-advisor](https://github.com/TDQuecHi227/s3-data-lifecycle-advisor)

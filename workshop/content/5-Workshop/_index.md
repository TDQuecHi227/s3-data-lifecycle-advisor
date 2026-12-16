---
title: "Workshop"
date: 2026-12-16
weight: 5
chapter: false
pre: " <b> 5. </b> "
---

# S3 Data Lifecycle Advisor with Amazon Bedrock

A **read-only, human-in-the-loop** advisor that analyzes Amazon S3 metadata and access evidence and recommends cost-effective Storage Classes and Lifecycle rules. A deterministic Rule Engine makes the safety decisions; Amazon Bedrock only explains them. The system never deletes objects and never writes a Lifecycle configuration to production.

![Architecture](/images/5-Workshop/5.1-Workshop-overview/architecture.png)

#### Content

1. [Overview & Architecture](5.1-workshop-overview/)
2. [Prerequisites](5.2-prerequisites/)
3. [Part 1 - S3 Inventory, Glue & Athena](5.3-part1-data-analytics/)
4. [Part 2 - Rule Engine & Lifecycle Policy Gate](5.4-part2-rule-engine/)
5. [Part 3 - Bedrock, Step Functions & SNS](5.5-part3-bedrock-stepfunctions/)
6. [Testing & Validation](5.6-testing-validation/)
7. [Demo & AWS Console Evidence](5.7-demo-evidence/)
8. [Cost Estimation & Optimization](5.8-cost/)
9. [Clean-up](5.9-cleanup/)

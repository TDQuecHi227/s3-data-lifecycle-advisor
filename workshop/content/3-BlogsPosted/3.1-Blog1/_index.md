---
title: "Blog 1"
date: 2024-01-01
weight: 1
chapter: false
pre: " <b> 3.1. </b> "
---

# AMAZON RDS MULTI-AZ VS. READ REPLICAS: HIGH AVAILABILITY VS. READ SCALING

> **Original Post:** [AWS Study Group – Facebook](https://www.facebook.com/groups/awsstudygroupfcj/posts/2349923415772617/)  
> **Author:** Lê Vĩnh Thụy

When deploying relational databases with Amazon RDS (MySQL, PostgreSQL, or MariaDB), two concepts are frequently confused because both create an additional copy of your data: **Multi-AZ Deployment** and **Read Replicas**. It is common to see teams enable Multi-AZ hoping to offload `SELECT` queries from the primary server, or rely solely on a Read Replica as a disaster recovery standby.

In practice, these two features solve completely different architectural problems. This article summarizes official AWS documentation to clarify their replication mechanisms, failover capabilities, and cost trade-offs. *(Note: This post focuses on architectural mechanisms from AWS documentation and does not include production benchmark numbers.)*

![Amazon RDS Multi-AZ vs. Read Replicas](/images/3-BlogsPosted/rds-multi-az-vs-read-replicas.jpg)

---

### 1. Amazon RDS Multi-AZ: Solving High Availability

Multi-AZ is purpose-built for fault tolerance and maintaining service continuity during infrastructure disruptions—such as hardware failures, network loss in an Availability Zone (AZ), or planned system maintenance.

* **Synchronous Replication:** AWS automatically provisions a **Standby Instance** in a different Availability Zone within the same Region. Every write to the Primary DB is synchronously replicated to the Standby DB before the write is acknowledged to the application.
* **No Direct Read Traffic:** The Standby Instance remains passive; applications cannot connect to the Standby DB to run `SELECT` queries and offload the Primary DB.
* **Automatic Failover:** When the Primary DB fails, RDS automatically updates the endpoint's DNS CNAME record to point to the Standby DB (typically within 60–120 seconds). The application keeps using the same DB Endpoint without any code changes.

---

### 2. Amazon RDS Read Replicas: Solving Read Scaling

Unlike Multi-AZ, Read Replicas are designed to share read query load with the primary database in read-heavy workloads (such as e-commerce catalogs, product search, or analytics/reporting).

* **Asynchronous Replication:** Data from the Primary DB is replicated to one or more Read Replicas using the native replication mechanism of the underlying DB engine. Because it is asynchronous, write performance on the Primary DB is minimally impacted, though a small **Replication Lag** always exists.
* **Dedicated Read Endpoints:** Each Read Replica has its own independent DNS endpoint. Applications can route heavy reporting and analytical queries to a Replica so they do not contend with core transactional flows (orders, payments) on the Primary DB.
* **No Automatic Failover:** If the Primary DB goes down, a Read Replica does not automatically take over as the new primary. An administrator must manually **Promote** the Read Replica into a standalone DB instance and update the application's connection endpoint.

---

### 3. Core Differences & Cost Trade-offs

| Aspect | Amazon RDS Multi-AZ | Amazon RDS Read Replicas |
| :--- | :--- | :--- |
| **Primary Goal** | High Availability & automatic fault recovery | Read Scaling & offloading reporting queries |
| **Replication Mode** | Synchronous (`RPO = 0` on failover) | Asynchronous (small Replication Lag exists) |
| **Serves Read Queries?** | No (Standby is passive) | Yes (each Replica has its own Read Endpoint) |
| **Failover Behavior** | Automatic within 60–120s, same DB Endpoint | Manual Promote required + endpoint update |
| **Deployment Scope** | Different AZs within the **same Region** | Same AZ, different AZ, or **Cross-Region** |

* **Cost Trade-off:** Both features double instance and storage costs per added copy. For Dev/Test environments or early-stage student projects, running **Single-AZ with Automated Backups** is much more budget-friendly; Multi-AZ should be enabled for Production workloads that require strict SLA guarantees.

---

### 4. Pre-Selection Checklist for RDS Architecture

1. Is the current bottleneck **high read query volume**, or is **automatic recovery from an AZ outage** the top priority?
2. Can the read workload tolerate a few hundred milliseconds to a few seconds of replication delay (**Eventual Consistency**), or must it read the latest write immediately?
3. Has the backend application separated **Read/Write connection strings** (e.g., datasource routing) to actually leverage a Read Replica endpoint?
4. For critical **Production** systems, have you considered combining **Multi-AZ** on the Primary DB with **Read Replicas** for heavy reporting workloads?

---

### Conclusion

Amazon RDS Multi-AZ and Read Replicas do not replace each other—they complement two distinct operational needs: **Multi-AZ** protects the system against infrastructure failures through synchronous replication and automatic failover, while **Read Replicas** relieve the primary database under heavy read pressure. Understanding this distinction prevents wasted infrastructure spend and leads to a database architecture that fits real workload demands.

### Official AWS References

* [High availability (Multi-AZ) for Amazon RDS – Amazon RDS User Guide](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZ.html)
* [Working with DB instance read replicas – Amazon RDS User Guide](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ReadRepl.html)
* [Amazon RDS Pricing (Single-AZ vs. Multi-AZ & Read Replicas)](https://aws.amazon.com/rds/pricing/)
* [Best practices for Amazon RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_BestPractices.html)

`#AWS` `#AmazonRDS` `#MultiAZ` `#ReadReplica` `#DatabaseArchitecture` `#HighAvailability` `#CostOptimization` `#AWSStudyGroupVN` `#FCAJ`

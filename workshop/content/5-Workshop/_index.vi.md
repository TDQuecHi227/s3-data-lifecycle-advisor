---
title: "Workshop"
date: 2026-12-16
weight: 5
chapter: false
pre: " <b> 5. </b> "
---

# S3 Data Lifecycle Advisor với Amazon Bedrock

Trợ lý **chỉ đọc, có con người phê duyệt** (human-in-the-loop): phân tích metadata và bằng chứng truy cập của Amazon S3 để đề xuất Storage Class và Lifecycle rule tiết kiệm chi phí. Rule Engine xác định quyết định an toàn; Amazon Bedrock chỉ giải thích. Hệ thống không bao giờ xóa object và không ghi Lifecycle configuration lên production.

![Kiến trúc](/images/5-Workshop/5.1-Workshop-overview/architecture.png)

#### Nội dung

1. [Tổng quan & Kiến trúc](5.1-workshop-overview/)
2. [Điều kiện tiên quyết](5.2-prerequisites/)
3. [Phần 1 - S3 Inventory, Glue & Athena](5.3-part1-data-analytics/)
4. [Phần 2 - Rule Engine & Lifecycle Policy Gate](5.4-part2-rule-engine/)
5. [Phần 3 - Bedrock, Step Functions & SNS](5.5-part3-bedrock-stepfunctions/)
6. [Kiểm thử & Xác thực](5.6-testing-validation/)
7. [Demo & Ảnh AWS Console](5.7-demo-evidence/)
8. [Ước tính & Tối ưu chi phí](5.8-cost/)
9. [Dọn dẹp tài nguyên](5.9-cleanup/)

---
title: "S3 Data Lifecycle Advisor"
date: 2026-12-16
weight: 1
chapter: false
---

# S3 Data Lifecycle Advisor with Amazon Bedrock

**Team `5ChangLinhNguLam`** - First Cloud AI Journey (FCAJ), tháng 12/2026 - Region `us-east-1`

Trợ lý chỉ đọc, có con người phê duyệt: phân tích inventory, bằng chứng truy cập và lifecycle rule hiện có của Amazon S3 để đề xuất Storage Class và Lifecycle policy tiết kiệm chi phí. Rule Engine xác định quyết định an toàn; Amazon Bedrock chỉ giải thích. Hệ thống không bao giờ xóa object và không ghi Lifecycle configuration lên production.

![Architecture](/images/2-Proposal/architecture.png)

### Nhóm

| Thành viên | Vai trò |
|---|---|
| Trần Đào Quốc Huy | Team Lead / Cloud Architect, IaC & Proposal |
| Nguyễn Vũ Quân | Data & Analytics Engineer |
| Lê Vĩnh Thụy | Backend / Rule Engine |
| Nguyễn Đình Huy | AI & Workflow Engineer |
| Dương Minh Tâm | FinOps, QA & Workshop Integrator |

### Bắt đầu từ đâu

- **[Proposal](2-proposal/)** - bài toán, giải pháp, kiến trúc, kế hoạch, chi phí và rủi ro.
- **[Blogs](3-blogsposted/)** - các bài blog kỹ thuật chia sẻ trên cộng đồng AWS Study Group.
- **[Workshop](5-workshop/)** - lab từng bước, kiểm thử, bằng chứng demo, chi phí và dọn dẹp.
- **Mã nguồn:** [github.com/TDQuecHi227/s3-data-lifecycle-advisor](https://github.com/TDQuecHi227/s3-data-lifecycle-advisor)

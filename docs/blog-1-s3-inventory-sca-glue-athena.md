# Phân biệt S3 Inventory và S3 Storage Class Analysis — Cách phân tích metadata S3 bằng AWS Glue và Amazon Athena

> **Tác giả:** [Họ tên Thành viên 2] — [MSSV]  
> **Tài khoản đăng bài (AWS Study Group):** [Tên tài khoản công khai — KHÔNG đăng ẩn danh]  
> **Chuyên mục:** Amazon S3 / Data Analytics / FinOps  

---

## 1. Sai lầm phổ biến nhất khi tối ưu chi phí Amazon S3

Rất nhiều kỹ sư khi muốn giảm chi phí Amazon S3 đều bắt đầu bằng một giả định nghe có vẻ hợp lý:

> *"File nào có `LastModifiedDate` cũ hơn 30 ngày thì chuyển sang `S3 Standard-IA` cho rẻ!"*

Đây là **một cái bẫy tốn kém**:
1. **`LastModifiedDate` KHÔNG phải là `LastAccessed`.** Một file cấu hình, bảng tra cứu (lookup table) hoặc tập dữ liệu ML được upload 6 tháng trước vẫn có thể bị đọc hàng nghìn lần mỗi ngày. Nếu chuyển nhầm sang `Standard-IA`, phí truy xuất dữ liệu (retrieval fee) sẽ vượt xa phần tiết kiệm dung lượng.
2. **S3 Inventory KHÔNG chứa tần suất truy cập.** S3 Inventory chỉ liệt kê metadata trạng thái của object (`size`, `last_modified_date`, `storage_class`, `version_id`, `is_latest`, `is_delete_marker`, `object_lock_mode`, `object_lock_legal_hold_status`).
3. **Object nhỏ hơn 128 KB (`131,072 bytes`)** khi chuyển sang `Standard-IA` vẫn bị tính tối thiểu 128 KB/object và phát sinh phí chuyển đổi (lifecycle transition fee) — khiến hóa đơn S3 tăng thay vì giảm.

## 2. Phân biệt rõ S3 Inventory và S3 Storage Class Analysis (SCA)

| Tiêu chí | Amazon S3 Inventory | Amazon S3 Storage Class Analysis (SCA) |
| :--- | :--- | :--- |
| **Bản chất dữ liệu** | **Metadata trạng thái object** (inventory snapshot) | **Bằng chứng truy cập (access evidence)** |
| **Thông tin cung cấp** | `key`, `size`, `last_modified_date`, `storage_class`, `version_id`, `is_latest`, `is_delete_marker`, Object Lock / Legal Hold | `retrieval_requests`, `retrieved_bytes`, `storage_bytes` theo prefix/tag và nhóm tuổi (`object_age_bucket`) |
| **Định dạng xuất** | Parquet / ORC / CSV (khuyến nghị **Parquet** cho Athena) | CSV |
| **Câu hỏi trả lời được** | Bucket đang có bao nhiêu object? Object nào `>= 128 KiB` và cũ > 30 ngày? Key nào tích tụ quá nhiều noncurrent versions? Object nào đang bật Object Lock / Legal Hold? | Prefix hoặc tag này thực sự ít được truy cập (`infrequent access`) hay vẫn đang đọc rất nhiều (`hot`)? |

**Nguyên tắc vàng:** Muốn đề xuất chuyển `STANDARD` → `STANDARD_IA` một cách an toàn, ta bắt buộc phải kết hợp **cả hai nguồn bằng chứng**:
- **Age & Size & Protection Evidence** từ **S3 Inventory**
- **Access Evidence** từ **S3 Storage Class Analysis**

Nếu một prefix có tuổi > 30 ngày nhưng chưa có dữ liệu từ SCA, hệ thống nên gắn nhãn **`NEEDS_EVIDENCE`** thay vì đoán mò.

## 3. Kiến trúc phân tích bằng AWS Glue Data Catalog & Amazon Athena

Để truy vấn dữ liệu S3 Inventory (Parquet) và SCA (CSV) theo kiểu serverless (trả tiền theo dung lượng quét):

1. **Tách riêng S3 prefix cho từng định dạng dữ liệu** trong `InventoryBucket`:
   - `fixtures/inventory-parquet/` → bảng Glue `object_inventory_parquet`
   - `fixtures/inventory-csv/` → bảng Glue `object_inventory_csv`
   - `fixtures/storage-class-analysis/` → bảng Glue `storage_class_analysis_csv`
2. **Dùng Athena Workgroup riêng** (`s3-lifecycle-advisor-workgroup`) cấu hình sẵn Output Location (`QueryResultsBucket`) và bật mã hóa `SSE_S3`.
3. **Tránh tuyệt đối `SELECT *`** — luôn chỉ định rõ cột cần dùng vì Parquet lưu theo cột (columnar storage), chỉ đọc các cột cần thiết giúp giảm tới 80–90% chi phí quét dữ liệu trên Athena.

## 4. Bộ 4 truy vấn Athena thực chiến

### 4.1. Thống kê dung lượng theo Storage Class

```sql
SELECT
    storage_class,
    COUNT(1) AS object_count,
    COALESCE(SUM(size), 0) AS total_bytes,
    ROUND(COALESCE(SUM(size), 0) / 1073741824.0, 6) AS total_gib
FROM s3_lifecycle_advisor.object_inventory_parquet
WHERE is_latest = true
  AND is_delete_marker = false
GROUP BY storage_class
ORDER BY total_bytes DESC;
```

### 4.2. Lọc object `STANDARD` đủ ngưỡng `>= 128 KiB` và tuổi > 30 ngày

```sql
SELECT
    CASE WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/')) ELSE '' END AS prefix,
    key,
    size,
    last_modified_date,
    date_diff('day', last_modified_date, current_timestamp) AS age_days,
    COALESCE(object_lock_mode, '') AS object_lock_mode,
    COALESCE(object_lock_legal_hold_status, 'OFF') AS object_lock_legal_hold_status
FROM s3_lifecycle_advisor.object_inventory_parquet
WHERE is_latest = true
  AND is_delete_marker = false
  AND storage_class = 'STANDARD'
  AND size >= 131072
  AND last_modified_date < current_timestamp - interval '30' day
ORDER BY size DESC;
```

### 4.3. Phát hiện key tích lũy nhiều Noncurrent Versions

Khi bật S3 Versioning nhưng quên cấu hình `NoncurrentVersionExpiration`, các bản ghi cũ âm thầm đội chi phí:

```sql
SELECT
    key,
    COUNT(1) AS noncurrent_version_count,
    ROUND(COALESCE(SUM(size), 0) / 1073741824.0, 6) AS noncurrent_total_gib
FROM s3_lifecycle_advisor.object_inventory_parquet
WHERE is_latest = false
  AND is_delete_marker = false
GROUP BY key
HAVING COUNT(1) > 5
ORDER BY noncurrent_version_count DESC;
```

### 4.4. Kết hợp Access Evidence (SCA) và kiểm tra Object Lock

Kết hợp bảng `storage_class_analysis_csv` với `object_inventory_parquet` theo prefix giúp nhận diện rõ:
- `reports/`: cũ > 30 ngày, `>= 128 KiB`, `retrieval_requests` rất thấp → ứng viên hợp lệ cho `STANDARD_IA`.
- `hot/`: dù cũ > 30 ngày nhưng `retrieval_requests` hàng nghìn lượt → giữ nguyên `STANDARD`.
- `archive/`: có `object_lock_mode = COMPLIANCE` và `legal_hold = ON` → không tự động expire, chuyển sang quy trình phê duyệt thủ công.

## 5. Kết luận

Tối ưu chi phí S3 bền vững không bắt đầu từ việc bật Lifecycle Rule hàng loạt, mà bắt đầu từ **dữ liệu đúng**: phân tách rõ **S3 Inventory** (metadata trạng thái) và **Storage Class Analysis** (tần suất truy cập), lưu ở định dạng Parquet, và phân tích bằng **AWS Glue + Amazon Athena** với các truy vấn có kiểm soát (không `SELECT *`, có kiểm tra freshness ≤ 48 giờ).

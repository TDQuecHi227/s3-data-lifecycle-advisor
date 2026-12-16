---
title: "Blog 3"
date: 2024-01-01
weight: 3
chapter: false
pre: " <b> 3.3. </b> "
---

# AWS SERVERLESS ARCHITECTURE: XÂY DỰNG HỆ THỐNG WEB KHÔNG CẦN QUẢN LÝ SERVER VỚI AWS LAMBDA VÀ API GATEWAY

> **Bài viết gốc:** [AWS Study Group – Facebook](https://www.facebook.com/groups/awsstudygroupfcj/permalink/2370336720397953/)  
> **Tác giả:** Nguyễn Đình Huy

### Giới thiệu

Trong quá trình phát triển ứng dụng web, việc xây dựng và vận hành Backend thường đòi hỏi nhiều công việc liên quan đến quản lý máy chủ, cấu hình môi trường, triển khai ứng dụng và mở rộng tài nguyên khi lượng người dùng tăng lên. Đối với những hệ thống có lưu lượng truy cập không ổn định, việc duy trì máy chủ hoạt động liên tục đôi khi gây lãng phí tài nguyên và chi phí vận hành.

Để giải quyết vấn đề này, AWS cung cấp mô hình **Serverless Architecture** – kiến trúc điện toán đám mây cho phép nhà phát triển xây dựng và vận hành ứng dụng mà không cần trực tiếp quản lý máy chủ vật lý hoặc máy chủ ảo. Trong bài viết này, chúng ta sẽ tìm hiểu cách kết hợp ba dịch vụ của AWS gồm **Amazon API Gateway**, **AWS Lambda** và **Amazon DynamoDB** để xây dựng một hệ thống REST API quản lý công việc đơn giản.

![Sơ đồ kiến trúc AWS Serverless](/images/3-BlogsPosted/serverless-api-gateway-lambda-dynamodb.jpg)

---

### 1. Serverless Architecture là gì?

Serverless Architecture là mô hình kiến trúc trong đó nhà cung cấp Cloud chịu trách nhiệm quản lý phần lớn hạ tầng máy chủ bên dưới, bao gồm việc cấp phát tài nguyên, bảo trì và khả năng mở rộng. Điều này không có nghĩa là ứng dụng hoàn toàn không sử dụng máy chủ; thay vào đó, nhà phát triển không cần trực tiếp quản lý hệ điều hành, cấu hình máy chủ hay duy trì một máy chủ ứng dụng chạy liên tục.

| Tiêu chí | Kiến trúc truyền thống | Kiến trúc Serverless |
| :--- | :--- | :--- |
| **Hạ tầng** | Triển khai trên EC2 hoặc máy chủ tương đương | AWS quản lý hạ tầng thực thi bên dưới |
| **Bảo trì** | Tự quản lý OS, bản vá bảo mật và môi trường | Code chỉ chạy khi có sự kiện hoặc yêu cầu gọi đến |
| **Mở rộng** | Tự tính toán tài nguyên theo lưu lượng | Tự động điều chỉnh theo nhu cầu sử dụng |
| **Chi phí** | Tốn phí duy trì ngay cả khi không có request | Dựa trên mức độ sử dụng và số lần thực thi |

Serverless đặc biệt phù hợp với các ứng dụng có lưu lượng biến động, API Backend, hệ thống xử lý sự kiện và các ứng dụng cần triển khai nhanh.

---

### 2. Ba dịch vụ AWS được sử dụng

#### 2.1. Amazon API Gateway
Amazon API Gateway là dịch vụ cho phép tạo, xuất bản và quản lý các API để ứng dụng bên ngoài giao tiếp với Backend. Trong hệ thống này, API Gateway đóng vai trò là cổng tiếp nhận HTTP Request:
* Tiếp nhận các phương thức HTTP như `GET`, `POST`, `PUT` và `DELETE`.
* Định tuyến yêu cầu đến Lambda Function tương ứng.
* Hỗ trợ xác thực, kiểm soát truy cập, giới hạn lưu lượng (Throttling) và tích hợp với các dịch vụ AWS khác.

#### 2.2. AWS Lambda
AWS Lambda là dịch vụ điện toán Serverless cho phép chạy mã nguồn mà không cần tự quản lý máy chủ. Khi nhận được yêu cầu từ API Gateway, Lambda thực thi logic nghiệp vụ (kiểm tra dữ liệu đầu vào, truy vấn/cập nhật Database, trả kết quả về API Gateway) và tự động mở rộng số lượng phiên thực thi theo nhu cầu trong giới hạn quota của tài khoản.

#### 2.3. Amazon DynamoDB
Amazon DynamoDB là dịch vụ cơ sở dữ liệu NoSQL được AWS quản lý hoàn toàn, lưu trữ dữ liệu dưới dạng **Table**, **Item** và **Attribute**. Một bản ghi công việc có cấu trúc như sau:

```json
{
  "id": "TASK001",
  "title": "Learn AWS Lambda",
  "description": "Understand serverless architecture",
  "status": "In Progress"
}
```

DynamoDB hỗ trợ các tùy chọn dung lượng **On-Demand** hoặc **Provisioned Capacity** tùy theo nhu cầu hệ thống.

---

### 3. Thiết kế kiến trúc hệ thống

Chúng ta xây dựng hệ thống quản lý công việc (**Task Management API**) cho phép tạo, xem danh sách, cập nhật trạng thái và xóa công việc:

```text
USER / CLIENT
      │
      │ HTTP Request
      ▼
+----------------------+
|  Amazon API Gateway  |  (HTTP API)
+----------------------+
      │
      │ Invoke
      ▼
+----------------------+
|      AWS Lambda      |  (Business Logic & Data Validation)
+----------------------+
      │
      │ Read / Write
      ▼
+----------------------+
|   Amazon DynamoDB    |  (Tasks Table)
+----------------------+
```

**Luồng hoạt động:**
1. Người dùng gửi HTTP Request từ trình duyệt, ứng dụng hoặc công cụ kiểm thử API như Postman.
2. Amazon API Gateway tiếp nhận Request và xác định Endpoint, HTTP Method tương ứng.
3. API Gateway gọi AWS Lambda thông qua cơ chế tích hợp dịch vụ.
4. Lambda thực thi logic nghiệp vụ, sau đó sử dụng AWS SDK để truy vấn hoặc cập nhật dữ liệu trong DynamoDB.
5. DynamoDB trả kết quả cho Lambda; Lambda đóng gói thành HTTP Response trả về API Gateway.
6. API Gateway gửi kết quả cuối cùng đến Client.

---

### 4. Triển khai hệ thống trên AWS

1. **Tạo bảng dữ liệu trên Amazon DynamoDB:**  
   Vào **Amazon DynamoDB → Create table**, đặt tên bảng `Tasks`, Partition key là `id` (kiểu `String`), chọn **On-Demand Capacity**.

2. **Tạo AWS Lambda Function:**  
   Vào **AWS Lambda → Create function → Author from scratch**, đặt tên `TaskManagementFunction`, chọn Runtime **Python**. Cấp quyền tối thiểu qua IAM Execution Role (`GetItem`, `PutItem`, `Scan`, `UpdateItem`, `DeleteItem` trên đúng bảng `Tasks`) và cấu hình biến môi trường `TABLE_NAME = Tasks` để tách cấu hình khỏi mã nguồn.

3. **Tạo API bằng Amazon API Gateway:**  
   Vào **Amazon API Gateway → Create API → HTTP API**, tạo Integration kết nối tới `TaskManagementFunction` và khai báo các Route:

   | HTTP Method | Endpoint | Chức năng |
   | :--- | :--- | :--- |
   | `GET` | `/tasks` | Lấy danh sách công việc |
   | `POST` | `/tasks` | Tạo công việc mới |
   | `GET` | `/tasks/{id}` | Lấy chi tiết công việc |
   | `PUT` | `/tasks/{id}` | Cập nhật công việc |
   | `DELETE` | `/tasks/{id}` | Xóa công việc |

4. **Kiểm thử hệ thống:**  
   Dùng Postman gửi HTTP Request đến Invoke URL, ví dụ:
   ```http
   POST /tasks
   Content-Type: application/json

   {
     "id": "TASK001",
     "title": "Learn AWS",
     "description": "Study Lambda and DynamoDB",
     "status": "Pending"
   }
   ```
   Sau đó kiểm tra lại bằng `GET /tasks`, `PUT /tasks/{id}` và `DELETE /tasks/{id}`.

---

### 5. Những ưu điểm và hạn chế của Serverless

* **Ưu điểm:** Giảm công việc quản lý hạ tầng, tự động mở rộng theo quota, tối ưu chi phí theo mức sử dụng thực tế và triển khai nhanh nhờ các dịch vụ quản lý sẵn.
* **Hạn chế:** Độ trễ **Cold Start** khi hàm ít được gọi, giới hạn thời gian chạy/bộ nhớ cho tác vụ dài, khó khăn hơn khi debug hệ thống phân tán và phụ thuộc sâu vào dịch vụ của nhà cung cấp.

---

### 6. Bảo mật và các lưu ý khi triển khai

* Áp dụng IAM Role theo nguyên tắc **Least Privilege**; không lưu Access Key hoặc Secret Key trong mã nguồn.
* Thiết lập xác thực/phân quyền cho API khi có dữ liệu riêng tư và luôn kiểm tra dữ liệu đầu vào.
* Sử dụng **Amazon CloudWatch Logs** để theo dõi lỗi và cấu hình giới hạn lưu lượng (Throttling) để giảm nguy cơ lạm dụng API.

---

### Kết luận

Serverless Architecture là hướng tiếp cận quan trọng khi phát triển ứng dụng Cloud hiện đại. Kết hợp Amazon API Gateway, AWS Lambda và Amazon DynamoDB giúp xây dựng Backend API linh hoạt mà không cần quản lý máy chủ truyền thống, nhưng vẫn cần cân nhắc dựa trên đặc điểm workload, hiệu năng, chi phí và khả năng vận hành thực tế.

### Tài liệu tham khảo

* [Tutorial: Create a CRUD HTTP API with Lambda and DynamoDB – AWS Documentation](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-dynamo-db.html)
* [AWS Lambda Developer Guide](https://docs.aws.amazon.com/lambda/latest/dg/welcome.html)
* [Amazon API Gateway Documentation](https://docs.aws.amazon.com/apigateway/latest/developerguide/welcome.html)
* [Amazon DynamoDB Developer Guide](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Introduction.html)
* [AWS Well-Architected Framework – Serverless Applications Lens](https://docs.aws.amazon.com/wellarchitected/latest/serverless-applications-lens/welcome.html)

`#AWS` `#AmazonWebServices` `#Serverless` `#AWSLambda` `#APIGateway` `#DynamoDB` `#CloudComputing` `#CloudArchitecture`

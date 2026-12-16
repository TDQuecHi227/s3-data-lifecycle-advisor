---
title: "Blog 3"
date: 2024-01-01
weight: 3
chapter: false
pre: " <b> 3.3. </b> "
---

# AWS SERVERLESS ARCHITECTURE: BUILDING A WEB APPLICATION WITH AWS LAMBDA, API GATEWAY, AND DYNAMODB

> **Original Post:** [AWS Study Group – Facebook](https://www.facebook.com/groups/awsstudygroupfcj/permalink/2370336720397953/)  
> **Author:** Nguyễn Đình Huy

### Introduction

In web application development, building and operating a backend often involves server provisioning, environment configuration, deployments, and scaling resources as traffic grows. For workloads with unpredictable traffic, keeping servers running 24/7 can waste both compute resources and operational budget.

To address this, AWS provides the **Serverless Architecture** model—allowing developers to build and run applications without directly managing physical or virtual servers. In this article, we walk through combining **Amazon API Gateway**, **AWS Lambda**, and **Amazon DynamoDB** to build a simple Task Management REST API.

![AWS Serverless Architecture Diagram](/images/3-BlogsPosted/serverless-api-gateway-lambda-dynamodb.jpg)

---

### 1. What Is Serverless Architecture?

Serverless Architecture is a cloud execution model where the cloud provider manages most of the underlying server infrastructure, including resource provisioning, patching, and scaling. This does not mean there are no servers—rather, developers do not need to manage the operating system, server configuration, or keep an application server running continuously.

| Aspect | Traditional Architecture | Serverless Architecture |
| :--- | :--- | :--- |
| **Infrastructure** | Deploy on EC2 or equivalent servers | AWS manages the underlying execution layer |
| **Maintenance** | Manage OS, security patches, and runtime config | Code runs on demand when triggered by events/requests |
| **Scaling** | Must capacity-plan and configure scaling | Automatically scales with demand |
| **Billing** | Pays for running instances even when idle | Pay-per-use based on requests and execution time |

Serverless fits especially well for variable-traffic apps, backend APIs, event-driven pipelines, and rapid prototyping.

---

### 2. Three Core AWS Services Used

#### 2.1. Amazon API Gateway
Amazon API Gateway lets you create, publish, and manage APIs so external clients can communicate with your backend. Here, it acts as the entry point for HTTP requests:
* Accepts HTTP methods such as `GET`, `POST`, `PUT`, and `DELETE`.
* Routes requests to the corresponding Lambda function.
* Supports authentication, access control, throttling, and integration with other AWS services.

#### 2.2. AWS Lambda
AWS Lambda is a serverless compute service that runs your code without managing servers. When invoked by API Gateway, Lambda executes business logic—validating input, querying or updating the database, and returning an HTTP response—and automatically scales concurrent executions within account quotas.

#### 2.3. Amazon DynamoDB
Amazon DynamoDB is a fully managed NoSQL database storing data in **Tables**, **Items**, and **Attributes**. A sample task item looks like:

```json
{
  "id": "TASK001",
  "title": "Learn AWS Lambda",
  "description": "Understand serverless architecture",
  "status": "In Progress"
}
```

DynamoDB supports **On-Demand** or **Provisioned Capacity** modes depending on workload predictability.

---

### 3. System Architecture Design

We build a **Task Management API** supporting creating, listing, updating, and deleting tasks:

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
|      AWS Lambda      |  (Business Logic & Validation)
+----------------------+
      │
      │ Read / Write
      ▼
+----------------------+
|   Amazon DynamoDB    |  (Tasks Table)
+----------------------+
```

**Request Flow:**
1. The client sends an HTTP request from a browser, app, or API tool like Postman.
2. API Gateway receives the request and matches the endpoint and HTTP method.
3. API Gateway invokes AWS Lambda via service integration.
4. Lambda runs the business logic and uses the AWS SDK to read/write data in DynamoDB.
5. DynamoDB returns the result to Lambda, which formats an HTTP response back to API Gateway.
6. API Gateway delivers the final response to the client.

---

### 4. Step-by-Step Deployment on AWS

1. **Create the DynamoDB Table:**  
   Open **Amazon DynamoDB → Create table**, name it `Tasks`, set Partition key `id` (`String`), and select **On-Demand Capacity**.

2. **Create the AWS Lambda Function:**  
   Open **AWS Lambda → Create function → Author from scratch**, name it `TaskManagementFunction`, choose **Python** runtime, and attach a least-privilege IAM Execution Role granting only `GetItem`, `PutItem`, `Scan`, `UpdateItem`, and `DeleteItem` on the `Tasks` table. Set an environment variable `TABLE_NAME = Tasks` to keep configuration separate from code.

3. **Create the HTTP API in Amazon API Gateway:**  
   Open **Amazon API Gateway → Create API → HTTP API**, connect it to `TaskManagementFunction`, and configure the routes:

   | HTTP Method | Endpoint | Purpose |
   | :--- | :--- | :--- |
   | `GET` | `/tasks` | List all tasks |
   | `POST` | `/tasks` | Create a new task |
   | `GET` | `/tasks/{id}` | Get task details |
   | `PUT` | `/tasks/{id}` | Update a task |
   | `DELETE` | `/tasks/{id}` | Delete a task |

4. **Test the API:**  
   Use Postman to send requests to the Invoke URL, for example:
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
   Then verify with `GET /tasks`, `PUT /tasks/{id}`, and `DELETE /tasks/{id}`.

---

### 5. Advantages and Limitations of Serverless

* **Advantages:** Reduced infrastructure management, automatic scaling within quotas, pay-per-use cost optimization, and faster time-to-market using managed services.
* **Limitations:** **Cold Start** latency on infrequent invocations, execution timeout/memory limits for long-running jobs, more distributed debugging complexity, and deeper coupling to AWS-specific services.

---

### 6. Security & Best Practices

* Apply **Least Privilege** on IAM Roles; never hardcode Access Keys or Secret Keys in source code.
* Configure API authentication/authorization when handling private data, and validate all incoming payloads.
* Enable **Amazon CloudWatch Logs** for monitoring/debugging and configure **throttling** limits to prevent API abuse.

---

### Conclusion

Combining **Amazon API Gateway**, **AWS Lambda**, and **Amazon DynamoDB** lets developers build scalable backend APIs without managing traditional servers. Choosing Serverless should still be evaluated against workload characteristics, latency requirements, cost, and operational needs.

### Official AWS References

* [Tutorial: Create a CRUD HTTP API with Lambda and DynamoDB](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-dynamo-db.html)
* [AWS Lambda Developer Guide](https://docs.aws.amazon.com/lambda/latest/dg/welcome.html)
* [Amazon API Gateway Documentation](https://docs.aws.amazon.com/apigateway/latest/developerguide/welcome.html)
* [Amazon DynamoDB Developer Guide](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Introduction.html)
* [AWS Well-Architected Framework – Serverless Applications Lens](https://docs.aws.amazon.com/wellarchitected/latest/serverless-applications-lens/welcome.html)

`#AWS` `#AmazonWebServices` `#Serverless` `#AWSLambda` `#APIGateway` `#DynamoDB` `#CloudComputing` `#CloudArchitecture`

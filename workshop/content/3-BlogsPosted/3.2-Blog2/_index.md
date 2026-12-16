---
title: "Blog 2"
date: 2024-01-01
weight: 2
chapter: false
pre: " <b> 3.2. </b> "
---

# AUTOMATIC THUMBNAIL GENERATION ON S3 UPLOAD USING S3 EVENT NOTIFICATIONS AND AWS LAMBDA

> **Original Post:** [AWS Study Group – Facebook](https://www.facebook.com/groups/awsstudygroupfcj/posts/2355881018510190/)  
> **Author:** Nguyễn Vũ Quân

When building web applications that allow users to publish posts or update profile avatars, a common bottleneck is that original uploaded images are often several megabytes in size. If a feed or list page displays dozens of posts at once and downloads full-resolution originals, page loads become slow and consume excessive bandwidth.

The traditional approach is to have the backend receive the image, compress it synchronously inside the API request lifecycle, and then store it. However, this slows down API response times and can easily exhaust server CPU or memory when multiple users upload images concurrently.

To offload this heavy processing from the main request path, we adopted an **Event-Driven Architecture** on AWS. Below is the solution flow and three practical lessons learned during implementation.

![Architecture: Automatic Thumbnail Generation on S3 Upload](/images/3-BlogsPosted/s3-lambda-thumbnail-architecture.jpg)

---

### 1. Solution Architecture

Instead of making the backend do everything, the storage layer automatically triggers background processing whenever a new file arrives:

* **Amazon S3** stores two separate locations: one for original uploads (`uploads/`) and one for resized images (`thumbnails/`).
* **S3 Event Notifications** act as a sensor, automatically emitting an event when a new image object is created in the source prefix/bucket.
* **AWS Lambda** receives the event from S3, fetches the original image into temporary memory, resizes and compresses it using an image-processing library (such as **Sharp** on Node.js or **Pillow** on Python), and writes the result back to `thumbnails/`.

---

### 2. How the Workflow Runs in Practice

1. The user uploads the original image to S3 under `uploads/` via the application. The upload completes immediately without waiting for image compression.
2. Once the object is written, S3 fires an `ObjectCreated` event containing the bucket name and object key to AWS Lambda.
3. The Lambda function wakes up, reads the source image from S3, resizes it to a standard dimension (e.g., `300x300` px), and compresses it for web delivery.
4. Lambda saves the processed image to `thumbnails/` with a matching key and terminates. When the frontend renders list views, it simply loads the lightweight image from `thumbnails/`.

---

### 3. Three Key Pitfalls to Avoid

1. **Avoid the Infinite Loop Trap:**  
   This is the most classic mistake when first configuring S3 triggers. If you write the output thumbnail back to the same prefix/bucket as the input without a Prefix/Suffix filter, the newly created thumbnail triggers another S3 event, invoking Lambda in an endless loop. Always separate `uploads/` and `thumbnails/` (or use two separate buckets) and configure the trigger strictly on the upload source.

2. **Lambda RAM Allocation Controls Processing Speed:**  
   In AWS Lambda, CPU power scales proportionally with allocated memory. For CPU-intensive image processing, leaving Lambda at the default `128 MB` results in slow execution and frequent out-of-memory errors. Increasing memory to `512 MB` or `1024 MB` speeds up compression several times over—reducing total duration so the actual cost remains nearly the same.

3. **Package Native Libraries for the Target OS:**  
   Image libraries like Sharp and Pillow rely on native C/C++ binaries. Installing them on Windows and zipping `node_modules` or `site-packages` directly to Lambda (which runs on Amazon Linux) will fail with missing module errors. Always build dependencies inside Docker or use **Lambda Layers** matching AWS's `x86_64` or `arm64` architecture.

---

### Conclusion

With this event-driven design, the main application's upload path stays responsive regardless of file size, and compute cost is incurred only for a few hundred milliseconds per uploaded image.

### Official AWS References

* [Using AWS Lambda with Amazon S3 – AWS Lambda Developer Guide](https://docs.aws.amazon.com/lambda/latest/dg/with-s3.html)
* [Amazon S3 Event Notifications – Amazon S3 User Guide](https://docs.aws.amazon.com/AmazonS3/latest/userguide/EventNotifications.html)
* [Working with Lambda layers – AWS Lambda Developer Guide](https://docs.aws.amazon.com/lambda/latest/dg/chapter-layers.html)

`#AWS` `#AWSStudyGroup` `#FCAJ` `#AmazonS3` `#AWSLambda` `#Serverless` `#EventDriven` `#CloudComputing`

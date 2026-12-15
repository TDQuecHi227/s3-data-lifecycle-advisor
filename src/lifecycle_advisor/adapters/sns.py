"""Amazon SNS adapter for publishing S3 Data Lifecycle Advisor operator notifications."""

from __future__ import annotations

from typing import Any

import boto3

from lifecycle_advisor.config import DEFAULT_REGION
from lifecycle_advisor.policies.redaction import redact_text


class SnsAdapter:
    """Wrapper around Amazon SNS publish with subject length & control-char safety."""

    def __init__(self, client: Any | None = None, region_name: str = DEFAULT_REGION) -> None:
        self._client = client or boto3.client("sns", region_name=region_name)

    def publish_notification(
        self,
        *,
        topic_arn: str,
        subject: str,
        message: str,
    ) -> str:
        """Publish an operator notification email/message to SNS and return MessageId."""
        if not topic_arn:
            raise ValueError("SNS topic_arn is required.")
        # AWS SNS Subject must be ASCII/printable and <= 100 chars
        clean_subject = redact_text(subject.replace("\n", " "), max_length=99) or "S3 Lifecycle Advisor"
        response = self._client.publish(
            TopicArn=topic_arn,
            Subject=clean_subject,
            Message=message,
        )
        return str(response.get("MessageId", ""))

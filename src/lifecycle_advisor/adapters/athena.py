"""Amazon Athena query execution adapter with explicit status checks, timeout, and SQL guards."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any, Callable

import boto3

_SELECT_STAR_PATTERN = re.compile(r"\bselect\s+\*", re.IGNORECASE)
_FORBIDDEN_DML_PATTERN = re.compile(
    r"^\s*(drop|delete|update|insert|alter|create|truncate|merge)\b",
    re.IGNORECASE,
)


class UnsafeQueryError(ValueError):
    """Raised when an Athena query violates safety rules (e.g., SELECT * or DDL/DML)."""


class AthenaQueryError(RuntimeError):
    """Raised when an Athena query finishes in FAILED or CANCELLED state."""

    def __init__(self, query_execution_id: str, state: str, reason: str) -> None:
        self.query_execution_id = query_execution_id
        self.state = state
        self.reason = reason
        super().__init__(
            f"Athena query {query_execution_id} ended with state={state}: {reason}"
        )


class AthenaQueryTimeoutError(TimeoutError):
    """Raised when an Athena query exceeds the configured polling timeout."""

    def __init__(self, query_execution_id: str, timeout_seconds: int) -> None:
        self.query_execution_id = query_execution_id
        self.timeout_seconds = timeout_seconds
        super().__init__(
            f"Athena query {query_execution_id} timed out after {timeout_seconds}s"
        )


@dataclass(frozen=True)
class AthenaQueryResult:
    query_execution_id: str
    state: str
    columns: list[str]
    rows: list[dict[str, str | None]]
    data_scanned_bytes: int
    execution_time_ms: int


def _strip_sql_comments(sql: str) -> str:
    without_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    without_line = re.sub(r"--[^\n]*", " ", without_block)
    return without_line.strip()


def assert_safe_query(sql: str) -> None:
    """Reject SELECT * and non-read-only statements before sending SQL to Athena."""
    cleaned = _strip_sql_comments(sql)
    if not cleaned:
        raise UnsafeQueryError("SQL query must not be empty.")
    if _SELECT_STAR_PATTERN.search(cleaned):
        raise UnsafeQueryError("SELECT * is prohibited; specify explicit columns.")
    if _FORBIDDEN_DML_PATTERN.search(cleaned):
        raise UnsafeQueryError("Only read-only SELECT/WITH queries are allowed.")


class AthenaAdapter:
    """Execute read-only SQL queries via an Amazon Athena Workgroup."""

    def __init__(
        self,
        client: Any | None = None,
        region_name: str | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client or boto3.client("athena", region_name=region_name)
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn

    def run_query(
        self,
        sql: str,
        *,
        database: str,
        workgroup: str,
        output_location: str | None = None,
        timeout_seconds: int = 60,
        poll_interval_seconds: float = 1.0,
    ) -> AthenaQueryResult:
        """Start an Athena query, wait with timeout, and return structured rows."""
        assert_safe_query(sql)

        start_kwargs: dict[str, Any] = {
            "QueryString": sql,
            "QueryExecutionContext": {"Database": database},
            "WorkGroup": workgroup,
        }
        if output_location:
            start_kwargs["ResultConfiguration"] = {"OutputLocation": output_location}

        start_resp = self._client.start_query_execution(**start_kwargs)
        query_execution_id = start_resp["QueryExecutionId"]

        deadline = self._monotonic() + timeout_seconds
        execution: dict[str, Any] = {}
        state = "QUEUED"

        while True:
            exec_resp = self._client.get_query_execution(QueryExecutionId=query_execution_id)
            execution = exec_resp["QueryExecution"]
            status = execution["Status"]
            state = status["State"]

            if state == "SUCCEEDED":
                break
            if state in {"FAILED", "CANCELLED"}:
                reason = status.get("StateChangeReason", "Unknown Athena error")
                raise AthenaQueryError(query_execution_id, state, reason)
            if self._monotonic() >= deadline:
                try:
                    self._client.stop_query_execution(QueryExecutionId=query_execution_id)
                except Exception:
                    pass
                raise AthenaQueryTimeoutError(query_execution_id, timeout_seconds)

            self._sleep(poll_interval_seconds)

        columns, rows = self._fetch_rows(query_execution_id)
        stats = execution.get("Statistics", {})
        return AthenaQueryResult(
            query_execution_id=query_execution_id,
            state=state,
            columns=columns,
            rows=rows,
            data_scanned_bytes=int(stats.get("DataScannedInBytes", 0)),
            execution_time_ms=int(stats.get("EngineExecutionTimeInMillis", 0)),
        )

    def _fetch_rows(self, query_execution_id: str) -> tuple[list[str], list[dict[str, str | None]]]:
        columns: list[str] = []
        rows: list[dict[str, str | None]] = []
        next_token: str | None = None
        is_first_page = True

        while True:
            kwargs: dict[str, Any] = {"QueryExecutionId": query_execution_id}
            if next_token:
                kwargs["NextToken"] = next_token

            response = self._client.get_query_results(**kwargs)
            result_set = response.get("ResultSet", {})

            if not columns:
                col_info = result_set.get("ResultSetMetadata", {}).get("ColumnInfo", [])
                columns = [col["Name"] for col in col_info]

            raw_rows = result_set.get("Rows", [])
            start_idx = 1 if is_first_page else 0
            is_first_page = False

            for raw_row in raw_rows[start_idx:]:
                data_cells = raw_row.get("Data", [])
                record: dict[str, str | None] = {}
                for idx, col_name in enumerate(columns):
                    cell = data_cells[idx] if idx < len(data_cells) else {}
                    record[col_name] = cell.get("VarCharValue")
                rows.append(record)

            next_token = response.get("NextToken")
            if not next_token:
                break

        return columns, rows

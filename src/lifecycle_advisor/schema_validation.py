"""JSON Schema loader and Lambda-safe validator (uses jsonschema locally, pure-Python fallback in Lambda)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

try:
    from jsonschema import ValidationError as _JsonSchemaValidationError
    from jsonschema import validate as _jsonschema_validate

    _HAS_JSONSCHEMA = True
except ImportError:  # pragma: no cover - used in bare AWS Lambda Python 3.12 runtime
    _JsonSchemaValidationError = ValueError  # type: ignore[misc,assignment]
    _jsonschema_validate = None
    _HAS_JSONSCHEMA = False


class SchemaValidationError(ValueError):
    """Raised when a payload violates one of the canonical JSON Schemas."""


_PACKAGE_SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"
_REPO_SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schemas"


def load_schema(schema_filename: str) -> dict[str, Any]:
    """Load a JSON Schema by filename from repo schemas/ or packaged lifecycle_advisor/schemas/."""
    for base_dir in (_REPO_SCHEMA_DIR, _PACKAGE_SCHEMA_DIR):
        candidate = base_dir / schema_filename
        if candidate.exists():
            return dict(json.loads(candidate.read_text(encoding="utf-8")))
    raise FileNotFoundError(f"Schema file not found: {schema_filename}")


def _matches_single_type(value: Any, expected_type: str) -> bool:
    if expected_type == "null":
        return value is None
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return True


def _validate_fallback(instance: Any, schema: dict[str, Any], path: str = "$") -> None:
    """Deterministic pure-Python JSON Schema draft 2020-12 subset validator for AWS Lambda."""
    expected_type = schema.get("type")
    if expected_type is not None:
        allowed_types = [expected_type] if isinstance(expected_type, str) else list(expected_type)
        if not any(_matches_single_type(instance, t) for t in allowed_types):
            raise SchemaValidationError(
                f"{path}: expected type {expected_type!r}, got {type(instance).__name__}"
            )

    if "enum" in schema and instance not in schema["enum"]:
        raise SchemaValidationError(
            f"{path}: value {instance!r} is not one of allowed enum {schema['enum']!r}"
        )

    if isinstance(instance, str):
        min_len = schema.get("minLength")
        if min_len is not None and len(instance) < int(min_len):
            raise SchemaValidationError(f"{path}: string length {len(instance)} < minLength {min_len}")
        max_len = schema.get("maxLength")
        if max_len is not None and len(instance) > int(max_len):
            raise SchemaValidationError(f"{path}: string length {len(instance)} > maxLength {max_len}")
        pattern = schema.get("pattern")
        if pattern is not None and not re.search(pattern, instance):
            raise SchemaValidationError(f"{path}: string does not match pattern {pattern!r}")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        minimum = schema.get("minimum")
        if minimum is not None and instance < minimum:
            raise SchemaValidationError(f"{path}: value {instance} < minimum {minimum}")

    if isinstance(instance, list):
        min_items = schema.get("minItems")
        if min_items is not None and len(instance) < int(min_items):
            raise SchemaValidationError(f"{path}: array length {len(instance)} < minItems {min_items}")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for idx, item in enumerate(instance):
                _validate_fallback(item, item_schema, path=f"{path}[{idx}]")

    if isinstance(instance, dict):
        required_keys = schema.get("required", [])
        for req_key in required_keys:
            if req_key not in instance:
                raise SchemaValidationError(f"{path}: missing required property {req_key!r}")

        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra_keys = sorted(set(instance.keys()) - set(properties.keys()))
            if extra_keys:
                raise SchemaValidationError(
                    f"{path}: unexpected additional properties {extra_keys!r}"
                )

        for key, val in instance.items():
            if key in properties and isinstance(properties[key], dict):
                _validate_fallback(val, properties[key], path=f"{path}.{key}")


def validate_against_schema(
    instance: Any,
    schema_or_filename: str | dict[str, Any],
) -> None:
    """Validate instance against a schema dict or filename, raising SchemaValidationError on failure."""
    schema = (
        load_schema(schema_or_filename)
        if isinstance(schema_or_filename, str)
        else schema_or_filename
    )
    if _HAS_JSONSCHEMA and _jsonschema_validate is not None:
        try:
            _jsonschema_validate(instance=instance, schema=schema)
        except _JsonSchemaValidationError as exc:
            raise SchemaValidationError(str(exc.message)) from exc
    else:
        _validate_fallback(instance, schema)

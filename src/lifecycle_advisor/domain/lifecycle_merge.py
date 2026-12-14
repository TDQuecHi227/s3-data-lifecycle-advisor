"""Safe S3 Lifecycle Configuration merge, conflict detection, and unified diff generator."""

import copy
import difflib
import json
from typing import Any

_TIER_ORDER = {
    "STANDARD_IA": 1,
    "ONEZONE_IA": 1,
    "INTELLIGENT_TIERING": 1,
    "GLACIER_IR": 2,
    "GLACIER": 3,
    "DEEP_ARCHIVE": 4,
}


def _extract_prefix(rule: dict[str, Any]) -> str:
    flt = rule.get("Filter") or {}
    if "Prefix" in flt:
        return flt["Prefix"]
    if "And" in flt and isinstance(flt["And"], dict):
        return flt["And"].get("Prefix", "")
    return ""


def _prefixes_overlap(p1: str, p2: str) -> bool:
    if p1 == p2:
        return True
    if p1 == "" or p2 == "":
        return True
    return p1.startswith(p2) or p2.startswith(p1)


def _check_transition_order(transitions: list[dict[str, Any]]) -> list[str]:
    """Ensure colder storage classes do not trigger earlier than warmer ones."""
    errors: list[str] = []
    ordered = sorted(transitions, key=lambda t: t.get("Days", 0))
    highest_tier = 0
    for t in ordered:
        sc = t.get("StorageClass", "")
        tier = _TIER_ORDER.get(sc, 0)
        if tier < highest_tier:
            errors.append(
                f"Transition to {sc} at day {t.get('Days')} conflicts with a colder tier at an earlier day."
            )
        highest_tier = max(highest_tier, tier)
    return errors


def detect_rule_conflicts(
    existing_rules: list[dict[str, Any]],
    candidate_rules: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Detect duplicate IDs, overlapping transition timing conflicts, and expiration clashes."""
    conflicts: list[dict[str, str]] = []
    existing_ids = {r.get("ID") for r in existing_rules if r.get("ID")}

    for cand in candidate_rules:
        cand_id = cand.get("ID", "<unnamed>")
        cand_prefix = _extract_prefix(cand)
        cand_transitions = cand.get("Transitions", [])

        if cand_id in existing_ids:
            conflicts.append(
                {
                    "rule_id": cand_id,
                    "type": "DUPLICATE_RULE_ID",
                    "detail": f"Rule ID '{cand_id}' already exists in current Lifecycle Configuration.",
                }
            )
            continue

        for err in _check_transition_order(cand_transitions):
            conflicts.append({"rule_id": cand_id, "type": "INVALID_TRANSITION_ORDER", "detail": err})

        for ex in existing_rules:
            ex_id = ex.get("ID", "<unnamed>")
            ex_prefix = _extract_prefix(ex)
            if not _prefixes_overlap(cand_prefix, ex_prefix):
                continue

            combined = list(ex.get("Transitions", [])) + list(cand_transitions)
            for err in _check_transition_order(combined):
                conflicts.append(
                    {
                        "rule_id": cand_id,
                        "type": "TRANSITION_CONFLICT",
                        "detail": f"Conflict with existing rule '{ex_id}' (prefix '{ex_prefix}'): {err}",
                    }
                )

            ex_exp_days = (ex.get("Expiration") or {}).get("Days")
            if ex_exp_days is not None:
                for t in cand_transitions:
                    if t.get("Days", 0) >= ex_exp_days:
                        conflicts.append(
                            {
                                "rule_id": cand_id,
                                "type": "EXPIRATION_CONFLICT",
                                "detail": (
                                    f"Proposed transition at day {t.get('Days')} is >= existing expiration "
                                    f"day {ex_exp_days} in rule '{ex_id}'."
                                ),
                            }
                        )

    return conflicts


def lifecycle_diff(existing_config: dict[str, Any], proposed_config: dict[str, Any]) -> str:
    """Produce a unified diff comparing existing and proposed Lifecycle Configurations."""
    old = json.dumps(existing_config, indent=2, sort_keys=True).splitlines()
    new = json.dumps(proposed_config, indent=2, sort_keys=True).splitlines()
    return "\n".join(
        difflib.unified_diff(
            old,
            new,
            fromfile="lifecycle-existing.json",
            tofile="lifecycle-proposed.json",
            lineterm="",
        )
    )


def merge_lifecycle_rules(
    existing_rules: list[dict[str, Any]],
    candidate_rules: list[dict[str, Any]],
) -> dict[str, Any]:
    """Merge non-conflicting candidate rules into existing rules without overwriting them."""
    conflicts = detect_rule_conflicts(existing_rules, candidate_rules)
    conflicting_ids = {c["rule_id"] for c in conflicts}

    merged_rules = copy.deepcopy(existing_rules)
    for cand in candidate_rules:
        if cand.get("ID", "<unnamed>") not in conflicting_ids:
            merged_rules.append(copy.deepcopy(cand))

    existing_config = {"Rules": existing_rules}
    proposed_config = {"Rules": merged_rules}
    return {
        "existing_config": existing_config,
        "proposed_config": proposed_config,
        "conflicts": conflicts,
        "diff": lifecycle_diff(existing_config, proposed_config),
    }

"""Reconcile provider receipts with monetary attempts without changing source journals."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from blind_retail_review import read_jsonl


MONETARY_KINDS = {"agent", "user_simulator", "initial_judge", "machine_review"}


def amount(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected a nonnegative integer number of micro-yuan")
    return value


def load_attempts(journal):
    rows = read_jsonl(journal)
    if not rows or rows[0]["type"] != "limits":
        raise ValueError(f"Missing limits row in {journal}")
    attempts = {}
    for row in rows[1:]:
        event = row["type"]
        if event == "denied":
            continue
        key = row["id"]
        if event == "reserved":
            if key in attempts:
                raise ValueError(f"Repeated reservation {key} in {journal}")
            attempts[key] = {"reservation": row}
        elif event in {"usage", "settled"}:
            if key not in attempts or event in attempts[key]:
                raise ValueError(f"Unexpected {event} row for {key} in {journal}")
            attempts[key][event] = row
        else:
            raise ValueError(f"Unknown ledger event {event}")
    return attempts


def billing_report(journals, receipt_rows):
    receipts = {}
    for row in receipt_rows:
        receipt_id = row["provider_request_id"]
        reference = row["receipt_ref"]
        if not isinstance(receipt_id, str) or not receipt_id.strip() or receipt_id in receipts:
            raise ValueError("Blank or repeated provider request ID in receipts")
        if not isinstance(reference, str) or not reference.strip():
            raise ValueError("A local billing evidence reference is required")
        receipts[receipt_id] = (amount(row["cny_micros"]), reference)
    used_receipts = set()
    seen_provider_ids = set()
    attempts = []
    excluded = Counter()
    for journal in journals:
        for attempt_id, events in load_attempts(journal).items():
            reservation = events["reservation"]
            if reservation["kind"] not in MONETARY_KINDS:
                excluded[reservation["kind"]] += 1
                continue
            estimate = events.get("usage", {}).get("usage", {})
            settlement = events.get("settled", {})
            from_usage = estimate.get("providerRequestId")
            from_settlement = settlement.get("providerRequestId")
            if from_usage and from_settlement and from_usage != from_settlement:
                raise ValueError(f"Conflicting provider IDs for {attempt_id}")
            provider_id = from_usage or from_settlement
            if provider_id:
                if provider_id in seen_provider_ids:
                    raise ValueError(f"Repeated provider request ID across journals: {provider_id}")
                seen_provider_ids.add(provider_id)
            record = {
                "journal": str(journal),
                "attempt_id": attempt_id,
                "provider_request_id": provider_id,
                "reservation_cny_micros": amount(reservation["upperBound"]),
                "estimated_cny_micros": estimate.get("estimatedCnyMicros"),
            }
            actual = amount(settlement["actual"]) if settlement else None
            if provider_id in receipts:
                billed, reference = receipts[provider_id]
                used_receipts.add(provider_id)
                if actual is not None and actual != billed:
                    raise ValueError(f"Receipt disagrees with existing settlement for {attempt_id}")
                actual = billed
                record["receipt_ref"] = reference
            record["actual_cny_micros"] = actual
            record["status"] = "settled" if actual is not None else "unmatched_receipt" if provider_id else "unidentified"
            record["exceeded_reservation"] = actual is not None and actual > record["reservation_cny_micros"]
            attempts.append(record)
    unmatched = sorted(receipts.keys() - used_receipts)
    return {
        "mode": "readonly_reconciliation",
        "counts": dict(Counter(row["status"] for row in attempts)),
        "monetary_attempts_fully_settled": bool(attempts) and all(row["status"] == "settled" for row in attempts),
        "settled_cny_micros": sum(row["actual_cny_micros"] or 0 for row in attempts),
        "outstanding_reservations_cny_micros": sum(
            row["reservation_cny_micros"] for row in attempts if row["actual_cny_micros"] is None
        ),
        "any_exceeded_reservation": any(row["exceeded_reservation"] for row in attempts),
        "excluded_nonmonetary_attempts_by_kind": dict(excluded),
        "unmatched_receipt_ids": unmatched,
        "attempts": attempts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journals", nargs="+", type=Path)
    parser.add_argument("--receipts", type=Path)
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()
    journals = [path.resolve() for path in args.journals]
    if len(set(journals)) != len(journals):
        parser.error("Duplicate cost journal paths")
    paths = [*journals, *([args.receipts.resolve()] if args.receipts else [])]
    hashes = {str(path): sha256(path.read_bytes()).hexdigest() for path in paths}
    result = billing_report(journals, read_jsonl(args.receipts) if args.receipts else [])
    if any(sha256(path.read_bytes()).hexdigest() != hashes[str(path)] for path in paths):
        raise ValueError("An input changed during reconciliation; use finalized journals and receipts")
    result["inputs_sha256"] = hashes
    if args.summary_only:
        del result["attempts"]
        del result["inputs_sha256"]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Audit explicitly normalized accepted request/response events, offline."""
import argparse
import json
import os
import stat
import sys

MAX_BYTES = 4 * 1024 * 1024
MAX_EVENTS = 50_000
MAX_TICK = (1 << 63) - 1


def unique_keys(items):
    result = {}
    for key, val in items:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = val
    return result


def exact_keys(obj, required, optional=()):
    if type(obj) is not dict or not set(required) <= obj.keys() or obj.keys() - set(required) - set(optional):
        raise ValueError("invalid object fields")


def identifier(x):
    if type(x) is not str or not 1 <= len(x) <= 128 or not x.isascii() or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.:-" for c in x):
        raise ValueError("invalid identifier")
    return x


def tick(x):
    if type(x) is not int or not 0 <= x <= MAX_TICK:
        raise ValueError("invalid tick")
    return x


def reject_constant(_):
    raise ValueError("nonfinite JSON constant")


def load(path):
    # Check before opening to avoid blocking on special files even on systems
    # without O_NONBLOCK. Where supported, protect the final leaf at open and
    # verify the opened object; this is not path-tree confinement.
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise ValueError("input must be a regular file, not a symlink")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("input must be a regular file")
        with os.fdopen(fd, "rb") as f:
            fd = None  # ownership transferred
            raw = f.read(MAX_BYTES + 1)
    finally:
        if fd is not None:
            os.close(fd)
    if len(raw) > MAX_BYTES:
        raise ValueError("input too large")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys,
                      parse_constant=reject_constant)


def audit(doc):
    exact_keys(doc, ["run_id", "scope", "start_tick", "end_tick", "start_empty", "end_complete", "same_tick", "id_reuse", "events"], ["max_latency_ticks"])
    run_id = identifier(doc["run_id"])
    scope = doc["scope"]
    if type(scope) is not list or not 1 <= len(scope) <= 256:
        raise ValueError("invalid scope")
    scope = [identifier(c) for c in scope]
    if len(set(scope)) != len(scope):
        raise ValueError("duplicate scope channel")
    start, end = tick(doc["start_tick"]), tick(doc["end_tick"])
    if start > end:
        raise ValueError("reversed interval")
    for name in ("start_empty", "end_complete", "id_reuse"):
        if type(doc[name]) is not bool:
            raise ValueError("invalid boolean")
    if doc["same_tick"] not in ("record-order", "responses-first", "requests-first"):
        raise ValueError("invalid same_tick convention")
    bound = tick(doc["max_latency_ticks"]) if "max_latency_ticks" in doc else None
    events = doc["events"]
    if type(events) is not list or len(events) > MAX_EVENTS:
        raise ValueError("invalid events")
    parsed = []
    prev = start
    for i, ev in enumerate(events, 1):
        exact_keys(ev, ["tick", "kind", "channel", "transaction_id"])
        t, kind = tick(ev["tick"]), ev["kind"]
        ch, ident = identifier(ev["channel"]), identifier(ev["transaction_id"])
        if ch not in scope or kind not in ("request", "response") or not prev <= t <= end:
            raise ValueError("event outside scope or interval, unsorted or invalid kind")
        prev = t
        parsed.append((t, i, kind, ch, ident))
    if doc["same_tick"] != "record-order":
        first = "response" if doc["same_tick"] == "responses-first" else "request"
        parsed.sort(key=lambda e: (e[0], e[2] != first, e[1]))

    pending = {}
    completed = set()
    issues, unassessed, pairs, outstanding = [], [], [], []
    # A response before the first observed request cannot be reliably classified as
    # premature unless the run starts empty. Precompute future request positions.
    last_request = {(ch, ident): j for j, (_, _, kind, ch, ident) in enumerate(parsed) if kind == "request"}
    for j, (t, i, kind, ch, ident) in enumerate(parsed):
        key = ch, ident
        item = {"channel": ch, "transaction_id": ident, "event": i, "tick": t}
        if kind == "request":
            if key in pending:
                issues.append({"code": "duplicate_request", **item, "first_request_event": pending[key][1]})
            elif key in completed and not doc["id_reuse"]:
                issues.append({"code": "forbidden_reuse", **item})
            else:
                pending[key] = (t, i)
        elif key in pending:
            req_tick, req_idx = pending.pop(key)
            completed.add(key)
            latency = t - req_tick
            pair = {"channel": ch, "transaction_id": ident, "request_event": req_idx, "response_event": i, "latency_ticks": latency}
            pairs.append(pair)
            if bound is not None and latency > bound:
                issues.append({"code": "latency_exceeded", **pair})
        else:
            if key in completed:
                issues.append({"code": "duplicate_response", **item})
            elif not doc["start_empty"]:
                unassessed.append({"code": "unassessed_leading_response", **item})
                # Do not invent a completion or consume a future request.
            elif last_request.get(key, -1) > j:
                issues.append({"code": "premature_response", **item})
            else:
                issues.append({"code": "orphan_response", **item})
    for (ch, ident), (t, i) in pending.items():
        age = end - t
        item = {"channel": ch, "transaction_id": ident, "request_event": i, "age_ticks": age}
        outstanding.append(item)
        if doc["end_complete"]:
            issues.append({"code": "missing_response", **item})
        if bound is not None and age > bound:
            issues.append({"code": "outstanding_latency_exceeded", **item})
    # Incomplete observation never becomes a full-run clean certificate, even
    # when every observed transaction was matched. Boundary assumptions matter.
    status = "fail" if issues else "partial" if not doc["start_empty"] or not doc["end_complete"] else "pass"
    return {"run_id": run_id, "scope": scope, "start_tick": start, "end_tick": end,
            "start_empty": doc["start_empty"], "end_complete": doc["end_complete"],
            "same_tick": doc["same_tick"], "id_reuse": doc["id_reuse"], "max_latency_ticks": bound,
            "status": status, "event_count": len(parsed), "pairs": pairs,
            "issues": issues, "unassessed": unassessed, "outstanding": outstanding}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="normalized synthetic or authorized sanitized JSON")
    args = ap.parse_args()
    try:
        result = audit(load(args.input))
    except (OSError, UnicodeError, ValueError, RecursionError, TypeError):
        # Do not echo unauthorized paths, content or raw log fragments.
        print(json.dumps({"status": "invalid", "message": "invalid or unreadable normalized input"}))
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=True, sort_keys=True))
    return {"pass": 0, "fail": 1, "partial": 3}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())

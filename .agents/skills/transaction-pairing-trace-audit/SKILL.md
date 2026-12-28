---
name: transaction-pairing-trace-audit
description: Audit already-normalized accepted request and response events by channel and transaction ID, allowing out-of-order completions and explicit ID reuse. Use for trace pairing, missing/duplicate/orphan response checks and declared integer latency limits. Not a FIFO ordering test, protocol simulation, or raw log parser.
---

# Transaction pairing trace audit

1. Establish the exact run, admitted channels, integer tick unit, inclusive capture interval, whether start is known empty, whether all outstanding requests must be finished by the end, and same-tick ordering semantics. Do not infer these from a clean-looking trace. Confirm ID reuse policy and any latency bound.
2. Normalize only accepted events (not attempted handshakes, retry attempts, or raw signal samples). Do not invent responses or guess identities. Read [the input contract](references/contract.md) before forming JSON.
3. Run `python3 <skill-dir>/scripts/audit.py <normalized.json>`. Preserve exit status and the declared scope. Exit 0 means pass only within the declared model, 1 means observed violation, 2 invalid input, 3 partial observation without a detected violation.
4. Explain violations by event index and channel/ID, distinguish unmatched leading responses from known outstanding requests, and report measured integer latency without converting units unless the tick duration is known. Do not treat incomplete capture as full-run proof.
5. For changes to an RTL/software design, verify accepted events with the actual simulator/testbench separately. This skill verifies pairing evidence, not payload integrity, bus semantics, signal timing, arbitration, RTL correctness, or hardware behavior.

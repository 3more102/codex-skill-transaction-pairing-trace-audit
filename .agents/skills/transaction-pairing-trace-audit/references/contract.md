# Normalized contract

One JSON object, one run only. No arbitrary raw logs, PII, paths, payloads or credentials. All identifiers must be 1–128 ASCII letters, digits, underscore, hyphen, colon or period. Use pseudonyms: the report echoes these IDs. Input must be a regular file (not a symlink leaf or special file); this is not path-tree confinement. Nonfinite JSON constants, unknown fields, duplicate JSON keys, out-of-scope channels, noninteger ticks and backwards time are invalid. Limit 4 MiB, 50,000 events, 256 distinct channels; integer ticks 0 through 2^63−1.

Required top-level keys:

- `run_id`: opaque ID.
- `scope`: list of unique admitted channels; explicit and nonempty.
- `start_tick`, `end_tick`: inclusive declared observation interval.
- `start_empty`: true only if all modeled channels have no outstanding requests before start. Otherwise leading unmatched responses are unassessed, not automatically orphans.
- `end_complete`: true only if the checked run is obligated to finish every observed transaction by end. False leaves known outstanding requests listed, not missing.
- `same_tick`: "record-order" (input order), "responses-first", or "requests-first" (stable ordering within each kind).
- `id_reuse`: true permits reuse after a matched completion only; false disallows it.
- `events`: time-nondecreasing list of objects, each containing exactly `tick`, `kind` ("request" or "response"), `channel`, `transaction_id`.
- Optional `max_latency_ticks`: exact nonnegative integer; measured request-to-response latency or known pending age beyond the limit is a failure. Equality is allowed.

Every request can have at most one outstanding transaction per key. First accepted request remains authoritative on duplicates. No attempt is made to resolve an ambiguous duplicate by guessing; results remain failing. A response without pending request is duplicate if a completed transaction with that key exists, otherwise premature if a later request exists and start was empty, otherwise orphan if start was empty, otherwise unassessed. Invalid reuse does not create a new pending request. A response cannot be linked to future requests. For a delayed duplicate response after permitted ID reuse, ID alone cannot distinguish which generation it belongs to; generation IDs are necessary if that ambiguity is relevant.

Output indexes are original 1-based input rows, even when same-tick order is changed. Pair latency is exact tick difference. Pending age is end tick minus accepted request tick. This checker assumes complete event capture within the declared interval; it does not infer dropped events. On a partial start, unseen prior requests and prior ID use remain unknown. On a partial end, unknown future completions remain unassessed; known outstanding requests are listed. Empty complete captures pass only the modeled pairing requirement (no traffic is not coverage).

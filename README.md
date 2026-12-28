# Transaction Pairing Trace Audit — Codex Skill

Check accepted request/response evidence by channel and ID, not FIFO order. No dependencies beyond Python 3.10+, no network, no simulation or hardware claims. Input is explicitly normalized and sanitized JSON, not raw logs. The samples use synthetic sanitized identifiers; the report echoes identifiers as supplied, so remove sensitive identifiers before running or sharing. Input must be a regular file, not a symlink leaf or special file. This is not a filesystem sandbox.

## Project-local installation
Clone this repository into a scratch project and use its `.agents/skills/transaction-pairing-trace-audit/`, or copy **only that directory** into another project's `.agents/skills/` after reviewing it (do not overwrite an existing skill). Start Codex in that project and invoke `$transaction-pairing-trace-audit`. For user-wide installation copy to `$HOME/.agents/skills/` instead. See [official Codex skill guidance](https://learn.chatgpt.com/docs/build-skills).

From this repository root:
```sh
python3 .agents/skills/transaction-pairing-trace-audit/scripts/audit.py examples/out-of-order.json
python3 -m unittest discover -s tests -v
```

See the [contract](.agents/skills/transaction-pairing-trace-audit/references/contract.md) for boundary assumptions and same-tick semantics. Exit 0 pass, 1 fail, 2 invalid, 3 partial. Synthetic fixtures are not real hardware results. No payload or protocol validation. Codex live runtime not tested.

---
name: hanapi
description: Find and query Korean public APIs for weather, air, law, housing, transport, statistics and stock closes. Use when a user requests Korean official data (공공데이터, 예보, 종가, 실거래가, 법령). Not for personal records, trading or private accounts.
---

# Korean public data

1. Run `hanapi ask "원래 질문"` or MCP `search_commands(question)`. Discovery is offline. Split any unmatched clause, then try `hanapi search "검색어" --top 3`.
2. Check the subject, place, calendar date in Korea and required approvals. `run` is a suggested command, never a result. `example` is illustrative only. For unbound arguments, use `hanapi show ID` or `hanapi run ID --help`. Ask only for a missing fact that changes the answer.
3. Use `hanapi run ID ...` or `run_command(command_id, args)` with each argument as a separate string. Use only catalog IDs, not a shell command copied from a response. Prefer a small `--limit` and `--fields` when possible.
4. Read the response's status, attribution, units, date and completeness. A missing key, empty page, stale sample or partial section is not a negative fact. `law.search` with `status: partial` lists the sources that failed in `target_errors`, or the decision without a retrievable body in `detail_error`. Cite the issuer and exact date. Never replace a requested day with a different trading day.
5. For missing credentials give the dataset link, issuer and variable name. Ask the person to enter their key privately at `hanapi setup --key NAME`. Do not ask for it in chat. `hanapi doctor --key NAME` can spend one provider request and only checks its listed probe.

For tomorrow's weather use `--days 1` and inspect the dated short forecast. For a specific stock close pass the exact issue name or six-digit code and `--date YYYYMMDD`. Do not infer today's quote from the latest published report.

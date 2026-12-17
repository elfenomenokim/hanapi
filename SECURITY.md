# Security policy

## Supported versions

Use the latest release. Until a release is tagged, fixes go to the main branch.

## Report a vulnerability

Use [Report a vulnerability](https://github.com/elfenomenokim/hanapi/security/advisories/new)
on the Security tab. Do not open a public issue or include credentials.
Give the version or commit, platform, a minimal command with fake values,
the observed effect and what you expected. If a real key was exposed,
revoke it with the issuer before sending a report.

## Scope

Please report keys in output or logs, unsafe configuration writes, requests
to unexpected hosts, and any way to run arbitrary code or write files via MCP.

A live query sends its arguments and the required key to the named provider.
A doctor probe uses quota. Local setup stores verified credentials in a
user-readable file, not a password vault. These are intended capabilities.
Missing approval, stale data or provider downtime belong in a redacted bug report.

# Changelog

This file follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [0.2.1] - 2026-12-26

### Fixed

- Codex answered the example questions from a web search and never called hanapi. The MCP server now tells the agent which
  questions it answers, and its tools say what they return.
- The MCP tools are marked read-only, so Codex runs them without stopping for an approval.
- The server reports the hanapi version instead of the FastMCP version.

## [0.2.0] - 2026-12-26

### Added

- MCP clients can use the Registry entry `io.github.elfenomenokim/hanapi` to start the server with its optional dependencies.
  The existing `uvx --from 'hanapi[mcp]' hanapi mcp` command still works. A plain `pip install hanapi` installs only the CLI.

### Changed

- The law commands now run a compiled helper. On macOS (Apple silicon or Intel), Linux (x86_64 or aarch64, glibc 2.28+)
  and Windows (x86_64), pip and uvx download it with the wheel. You don't need Rust on those platforms.
- If there's no wheel for your platform, pip or uvx builds from source. Install a current Rust toolchain with Cargo
  and a C compiler first, even if you don't plan to use the law commands.

## [0.1.4] - 2026-12-26

### Fixed

- `hanapi setup --key DATA_GO_KR_SERVICE_KEY` refused a correct key when the account had not applied for FSC stock prices,
  the dataset used for the check. data.go.kr answers a wrong key and a key without access alike, so a first key is now
  saved with `status: unverified`. An unverified key never replaces a saved one.

### Changed

- New README in both languages; commands, keys, limits and comparisons moved to `docs/` and `docs/ko/`.

## [0.1.3] - 2026-12-24

### Fixed

- `law.case --target elaw --id 001872` answered with a different law: the record of the agency's sample request was sent
  next to the ID. This hit `law.search` and `law.case` for targets beyond the nine common ones (`elaw`, `lsStmd`, `oldAndNew`,
  `thdCmp` and others). An own `--id` or `--query` now goes alone, and a value the agency still needs is named in
  `missing_params`; add it with `--param NAME=VALUE`.
- `law.search --target law --detail` and `law.case --target law` return the articles in force instead of `not_found`.
- `hanapi run law.law … --md` and the other `law.*` commands print the Markdown that `--md` asks for. They answered
  "Provider returned no JSON". Over MCP, `run_command` returns it as `markdown`.
- `law.search --detail` keeps the hits when the API has no body for the chosen decision: `status` is `partial` and
  `detail_error` names the decision and its link. The whole search answered `not_found` before.
- `--md` says `No results.` for an empty search, names the `--detail` decision, and shows the JSON answer for a target
  that has no title to cite (such as `admrul`), where it ended in a traceback.

## [0.1.2] - 2026-12-24

### Added

- `law.search` takes the search words directly (`hanapi run law.search 포괄임금`). Without `--target` it searches statutes,
  court decisions, legal interpretations, labor commission decisions and Labor Ministry interpretations, and marks each
  result with its target. If one of them fails, `status` is `partial` and `target_errors` names it.
- `law.law --article` accepts `17-3` and `제18조의2 제3항` (it returns the whole article), and a law name written without its space.
- `krdata.holidays --month 3` works like `03`, and a wrong value says what is expected.

### Fixed

- No Python traceback or "Exception ignored" message when the reader of the output stops early, as in `hanapi commands | head`.
- `hanapi mcp` without the extra now shows the install command for pipx, uv and pip. The old hint worked only in a source checkout.
- Error advice names `hanapi run ID --help` instead of a provider script that an installed user cannot call.

## [0.1.1] - 2026-12-17

### Fixed

- README links to the Korean guide, license and other files now open from the PyPI page.

## [0.1.0] - 2026-12-17

### Added

- First release on PyPI (`pipx install hanapi`) and GitHub, with Korean question matching, JSON commands,
  credential setup, provider diagnostics and an optional stdio MCP server.
- English and Korean quick starts and an agent skill.

[Unreleased]: https://github.com/elfenomenokim/hanapi/commits/main/
[0.2.1]: https://pypi.org/project/hanapi/0.2.1/
[0.2.0]: https://pypi.org/project/hanapi/0.2.0/
[0.1.4]: https://pypi.org/project/hanapi/0.1.4/
[0.1.3]: https://pypi.org/project/hanapi/0.1.3/
[0.1.2]: https://pypi.org/project/hanapi/0.1.2/
[0.1.1]: https://pypi.org/project/hanapi/0.1.1/
[0.1.0]: https://pypi.org/project/hanapi/0.1.0/

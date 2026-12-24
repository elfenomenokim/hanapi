# Changelog

This file follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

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
[0.1.2]: https://pypi.org/project/hanapi/0.1.2/
[0.1.1]: https://pypi.org/project/hanapi/0.1.1/
[0.1.0]: https://pypi.org/project/hanapi/0.1.0/

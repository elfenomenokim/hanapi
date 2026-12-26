<div align="center">

<img src="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/logo.svg" width="96" height="96" alt="hanapi logo">

# hanapi

**Ask Claude about Korea and get the government's own data: weather, home prices, laws, buses.**

[한국어](https://github.com/elfenomenokim/hanapi/blob/main/README.ko.md) · [Connect](#connect) · [API keys](https://github.com/elfenomenokim/hanapi/blob/main/docs/keys.md) · [Commands](https://github.com/elfenomenokim/hanapi/blob/main/docs/commands.md)

[![PyPI](https://img.shields.io/pypi/v/hanapi)](https://pypi.org/project/hanapi/) [![license](https://img.shields.io/github/license/elfenomenokim/hanapi)](https://github.com/elfenomenokim/hanapi/blob/main/LICENSE)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/demo/dark.gif">
    <img src="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/demo/light.gif" width="880" alt="Asking for tomorrow's weather in Busan and getting the low, the high and the chance of rain">
  </picture>
</p>

South Korea publishes a great deal of public data, spread over many agencies, portals and API keys. hanapi puts 105 of those lookups behind one tool that an agent, or you, can ask.

Try asking Claude:

- "Will it be cold in Busan tomorrow? Any rain?"
- "Summarize last month's apartment sales in Jongno, Seoul."
- "How many days of annual leave does Korean law give? Quote the article."

Weather and home prices need a data.go.kr key, laws a [separate key](https://github.com/elfenomenokim/hanapi/blob/main/docs/keys.md). Both are free.

## Why use it

- **You don't need to know which agency has the data.** hanapi matches the question to a command and turns "tomorrow" or "yesterday" into a date in Korea.
- **One key opens about half of it.** 51 of the 105 commands run on a single data.go.kr key, including weather, air quality, home prices, buses, hospitals and holidays.
- **A missing key is not a dead end.** The answer names the key you need and links to the page that issues it.
- **You can check the source.** Results name the agency or link to its API, and the licence when the provider states one.

## Connect

**1. Add it to your agent.** You need [uv](https://docs.astral.sh/uv/getting-started/installation/).

```sh
# Claude Code
claude mcp add --scope user hanapi -- uvx --from 'hanapi[mcp]' hanapi mcp

# Codex
codex mcp add hanapi -- uvx --from 'hanapi[mcp]' hanapi mcp
```

For Claude Desktop, add this to its config file and restart the app.

```json
{
  "mcpServers": {
    "hanapi": { "command": "uvx", "args": ["--from", "hanapi[mcp]", "hanapi", "mcp"] }
  }
}
```

**2. Get a key.** Sign up at [data.go.kr](https://www.data.go.kr/) (the site is in Korean) and press **활용신청** (request access) on each dataset you want. For weather, that is the [short](https://www.data.go.kr/data/15084084/openapi.do) and [medium](https://www.data.go.kr/data/15059468/openapi.do) forecast; for home prices, [apartment sales](https://www.data.go.kr/data/15126469/openapi.do). The key is the same for all of them, but each needs its own request.

**3. Save the key.** In a terminal, run this line as it is and enter the key when asked.

```sh
uvx hanapi setup --key DATA_GO_KR_SERVICE_KEY
```

The key stays hidden and is saved only on your computer. Never paste it into a chat.

**4. Open a new conversation and ask.** "What's the weather in Busan tomorrow?"

Laws, patents, company filings and statistics need [their own keys](https://github.com/elfenomenokim/hanapi/blob/main/docs/keys.md). To use hanapi in a terminal, install it with `uv tool install hanapi` or `pipx install hanapi` and see [the commands](https://github.com/elfenomenokim/hanapi/blob/main/docs/commands.md).

## Before you use it

- You can ask your agent in English, and it translates. hanapi itself matches Korean questions only, and most results come back in Korean.
- Matching a question happens on your computer. An agency is contacted only when data is fetched. Your agent (Claude, Codex) sees your questions and the answers.
- Agencies set their own daily limits and update times. An empty result does not mean zero.
- Stock prices are daily closes, not live quotes.
- Checked on macOS and Linux. On Windows, only installing and starting it are tested.
- Check each agency's attribution and commercial-use terms before you reuse its data.

[All commands and limits](https://github.com/elfenomenokim/hanapi/blob/main/docs/commands.md) · [Similar tools](https://github.com/elfenomenokim/hanapi/blob/main/docs/commands.md#similar-tools) · [Changes](https://github.com/elfenomenokim/hanapi/blob/main/CHANGELOG.md) · [Contributing](https://github.com/elfenomenokim/hanapi/blob/main/CONTRIBUTING.md)

[![hanapi on Glama](https://glama.ai/mcp/servers/elfenomenokim/hanapi/badges/score.svg)](https://glama.ai/mcp/servers/elfenomenokim/hanapi)

<!-- mcp-name: io.github.elfenomenokim/hanapi -->

---

If it helps, a star makes it easier for the next person lost in Korean data portals to find it. Missing a dataset? [Open an issue](https://github.com/elfenomenokim/hanapi/issues).

[MIT](https://github.com/elfenomenokim/hanapi/blob/main/LICENSE) · A personal project, not affiliated with the agencies.

# Commands and limits

[Back](https://github.com/elfenomenokim/hanapi/blob/main/README.md) · [한국어](https://github.com/elfenomenokim/hanapi/blob/main/docs/ko/commands.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/diagrams/query.dark.png">
  <img src="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/diagrams/query.png" width="560" alt="hanapi ask finds the command on your computer without a key or a request. You check the place, the date and the key, then hanapi run asks the agency's API and returns JSON.">
</picture>

## Try it without a key

Try these offline examples in 30 seconds. No API key, account or model required. The last result is a dataset title, not a parking availability check.

```console
$ hanapi commands --fields id,title_ko --limit 2
{"commands": [{"id": "law.law", "title_ko": "법령 조문"}, {"id": "law.history", "title_ko": "법령 개정 연혁"}]}

$ hanapi search '근로기준법 60조' --top 1
{"matches": [{"id": "law.law", "title_ko": "법령 조문", "keys": ["LAW_GO_KR_OC"], "example": "hanapi run law.law --name '근로기준법' --article 60"}]}

$ hanapi run gg.search 주차 --rows 1 --fields items.name
{"ok": true, "source": "https://data.gg.go.kr/", "license": null, "items": [{"name": "장애인전용주차구역 위반 과태료 집계"}], "error": null}
```

## From a question to an exact day

```sh
hanapi ask "부산 내일 날씨랑 삼성전자 어제 종가 알려줘"
```

Use one call for both questions. Inspect `date_kst`, `missing_keys` and the dataset links. `run` is a suggested command; `executed: false` means no data was fetched. Run it only after checking the subject. If only `example` appears, supply your own arguments.

For tomorrow, `--days 1` starts **tomorrow**; read `daily[0].short_summary`. Weather uses [short](https://www.data.go.kr/data/15084084/openapi.do) and [medium](https://www.data.go.kr/data/15059468/openapi.do) forecasts. For yesterday, use the returned `--date YYYYMMDD` with the exact issue name or code. Check [FSC](https://www.data.go.kr/data/15094808/openapi.do) `latest_close[].date`; do not substitute a previous trading day. A fresh account needs approval before either result is available.

## Commands

- `hanapi ask "질문"` routes questions offline. `hanapi search "질문" --top 3` ranks alternatives.
- `hanapi commands --json` lists argument and output schemas. `hanapi show krdata.stock` describes one command.
- `hanapi run ID --help` shows the arguments. `hanapi run krdata.stock --code 005930 --date 20261027` requests one KST trading date, not a real-time quote.
- `--fields items.name` projects fields and `--limit 3` bounds lists. Provider pagination still applies.
- `hanapi run law.search 포괄임금` searches statutes, court decisions and three kinds of interpretations and decisions at once; `--target prec` picks one. If one source fails, `status` is `partial` and `target_errors` names it. `--detail` adds the text of the first hit or of `--id`; if the API has none, `detail_error` says so and the hits stay.
- `--md` on the `law.*` commands prints a short Markdown citation instead of JSON, e.g. `hanapi run law.law --name 근로기준법 --article 60 --md`. Over MCP it comes back as `markdown`.
- Exit code 0 means an answer, 1 a failed call with `error.code` and `error.action`, 2 a wrong command line or ID. If the reader stops early (`hanapi commands | head`), hanapi ends quietly with 141.
- `hanapi doctor` checks all configured providers. Probes use quota. Inspect each status and `error.url` for access problems.

## Agents in detail

Install the MCP extra and register the server in your client of choice. Restart the client if its PATH changed. Without the extra, `hanapi mcp` prints these install commands and ends with exit code 2.

```sh
uv tool install --force 'hanapi[mcp]'
# or: pipx install --force 'hanapi[mcp]'
# or: python -m pip install 'hanapi[mcp]'
claude mcp add --transport stdio hanapi -- hanapi mcp
codex mcp add hanapi -- hanapi mcp
```

The stdio tools are `search_commands(question)`, `run_command(command_id, args)` and `doctor(key=None)`. Pass argument tokens as an array, e.g. `["주차","--rows","1"]` with `gg.search`. No setup or archive writes over MCP.

For a CLI-only setup, install the [skill](https://github.com/elfenomenokim/hanapi/blob/main/SKILL.md) in either client. From the [source checkout](https://github.com/elfenomenokim/hanapi/blob/main/CONTRIBUTING.md#set-up), run:

```sh
mkdir -p ~/.claude/skills/hanapi ~/.agents/skills/hanapi
cp SKILL.md ~/.claude/skills/hanapi/SKILL.md
cp SKILL.md ~/.agents/skills/hanapi/SKILL.md
```

## Similar tools

- Choose [Public Data Lens](https://github.com/hike-lab/public-data-lens) to compare dataset quality and changes across monthly data.go.kr catalogs. Choose hanapi to query a supported API directly.
- [Korea Data.go.kr MCP Servers](https://github.com/Koomook/data-go-mcp-servers) lets you install separate servers for services such as pension enrollment and procurement. With hanapi, you search and run commands across providers in one CLI or MCP server.
- For Python data workflows, see [PublicDataReader](https://github.com/WooilJeong/PublicDataReader), [PyKrx](https://github.com/sharebook-kr/pykrx) for adjusted OHLCV histories and [OpenDartReader](https://github.com/FinanceData/OpenDartReader) for disclosure filters.

## Limits

- Local checks used macOS with Python 3.10 and 3.12. CI targets Ubuntu and macOS. Windows is untested.
- Keys, rate limits and update schedules vary by provider. Each data.go.kr dataset needs its own approval. An empty report does not mean zero.
- Food Safety Korea (식품의약품안전처 식품안전나라) requires its own key. Its API window is 06:00–19:00 KST. No CSV snapshots are distributed.
- Personal records, US FINRA accounts, notifications and dashboard cards are outside the CLI.
- MIT covers the code. Check each provider's data licence, including any KOGL attribution or noncommercial conditions, before reuse.

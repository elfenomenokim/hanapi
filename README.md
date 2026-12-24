<div align="center">

<img src="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/logo.svg" width="96" height="96" alt="A terminal prompt next to three data rows">

# hanapi

A CLI and MCP server for finding Korean public APIs by question and querying them as JSON.

[한국어](https://github.com/elfenomenokim/hanapi/blob/main/README.ko.md) · Python 3.10+

[![PyPI](https://img.shields.io/pypi/v/hanapi)](https://pypi.org/project/hanapi/) [![license](https://img.shields.io/github/license/elfenomenokim/hanapi)](https://github.com/elfenomenokim/hanapi/blob/main/LICENSE)

[Install](#install) · [Quick start](#quick-start) · [Why](#why) · [API keys](#api-keys) · [Agents](#agents) · [Reference](#reference)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/demo/dark.gif">
    <img src="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/demo/light.gif" width="880" alt="Listing two law commands and finding a Gyeonggi parking dataset without a key">
  </picture>
</p>

## Install

You need Python 3.10+.

```sh
pipx install hanapi
# or
uv tool install hanapi
# or, in a virtual environment
python -m pip install hanapi
```

For one command without installing, try `uvx hanapi --help`. The CLI uses the Python standard library. Only MCP needs the extra.

## Quick start

Try these offline examples in 30 seconds. No API key, account or model required. The last result is a dataset title, not a parking availability check.

```console
$ hanapi commands --fields id,title_ko --limit 2
{"commands": [{"id": "law.law", "title_ko": "법령 조문"}, {"id": "law.history", "title_ko": "법령 개정 연혁"}]}

$ hanapi search '근로기준법 60조' --top 1
{"matches": [{"id": "law.law", "title_ko": "법령 조문", "keys": ["LAW_GO_KR_OC"], "example": "hanapi run law.law --name '근로기준법' --article 60"}]}

$ hanapi run gg.search 주차 --rows 1 --fields items.name
{"ok": true, "source": "https://data.gg.go.kr/", "license": null, "items": [{"name": "장애인전용주차구역 위반 과태료 집계"}], "error": null}
```

### From a question to an exact day

```sh
hanapi ask "부산 내일 날씨랑 삼성전자 어제 종가 알려줘"
```

Use one call for both questions. Inspect `date_kst`, `missing_keys` and the dataset links. `run` is a suggested command; `executed: false` means no data was fetched. Run it only after checking the subject. If only `example` appears, supply your own arguments.

For tomorrow, `--days 1` starts **tomorrow**; read `daily[0].short_summary`. Weather uses [short](https://www.data.go.kr/data/15084084/openapi.do) and [medium](https://www.data.go.kr/data/15059468/openapi.do) forecasts. For yesterday, use the returned `--date YYYYMMDD` with the exact issue name or code. Check [FSC](https://www.data.go.kr/data/15094808/openapi.do) `latest_close[].date`; do not substitute a previous trading day. A fresh account needs approval before either result is available.

## Why

If you know the question but not the agency, try `hanapi ask "내일 부산 날씨"`. Matching runs locally without a model or a key, and only Korean questions match. Check the place and date before you call a provider with `run`.

- Choose [Public Data Lens](https://github.com/hike-lab/public-data-lens) to compare dataset quality and changes across monthly data.go.kr catalogs. Choose hanapi to query a supported API directly.
- [Korea Data.go.kr MCP Servers](https://github.com/Koomook/data-go-mcp-servers) lets you install separate servers for services such as pension enrollment and procurement. With hanapi, you search and run commands across providers in one CLI or MCP server.
- For Python data workflows, see [PublicDataReader](https://github.com/WooilJeong/PublicDataReader), [PyKrx](https://github.com/sharebook-kr/pykrx) for adjusted OHLCV histories and [OpenDartReader](https://github.com/FinanceData/OpenDartReader) for disclosure filters.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/diagrams/query.dark.png">
  <img src="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/diagrams/query.png" width="560" alt="hanapi ask finds the command on your computer without a key or a request. You check the place, the date and the key, then hanapi run asks the agency's API and returns JSON.">
</picture>

## API keys

`hanapi keys` reads the bundled `keys.json`. Follow an issuer link below. For data.go.kr, apply for **each dataset** as well. A doctor probe for one dataset never proves access to another.

<details>
<summary>All key issuers and signup links</summary>

| Variable | Issuer and signup | Approval |
|---|---|---|
| `DATA_GO_KR_SERVICE_KEY` | [공공데이터포털](https://www.data.go.kr/ugs/selectPublicDataUseGuideMetView.do) | per dataset |
| `ECOS_API_KEY` | [한국은행 ECOS](https://ecos.bok.or.kr/api/#/AuthKeyApply) | registration |
| `FOODSAFETY_API_KEY` | [식품안전나라](https://www.foodsafetykorea.go.kr/api/openApiInfo.do) | per dataset |
| `GG_OPENAPI_KEY` | [경기데이터드림](https://data.gg.go.kr/) | registration |
| `ITS_API_KEY` | [국가교통정보센터](https://www.its.go.kr/) | registration |
| `KIPRIS_API_KEY` | [KIPRIS Plus](https://plus.kipris.or.kr/portal/main/contents.do?menuNo=210165) | per product |
| `KOBIS_API_KEY` | [영화진흥위원회 KOBIS](https://www.kobis.or.kr/kobisopenapi/homepg/apiservice/searchServiceInfo.do) | registration |
| `KOSIS_API_KEY` | [국가데이터처 KOSIS](https://kosis.kr/openapi/serviceUse/serviceUseUnityReg_01Detail.do) | automatic |
| `KRX_OPEN_API_AUTH_KEY` | [한국거래소](https://openapi.krx.co.kr/) | existing keys only: new keys stop 2026-12-25, service ends 2027-01-29 |
| `LAW_GO_KR_OC` | [법제처](https://open.law.go.kr/LSO/openApi/cuAskList.do) | ip registration |
| `MAFRA_API_KEY` | [농림축산식품 공공데이터포털](https://data.mafra.go.kr/opendata/data/indexOpenDataDetail.do?data_id=20150827000000000464) | ip registration |
| `OPEN_DART_API_KEY` | [금융감독원 OpenDART](https://opendart.fss.or.kr/uss/umt/EgovMberInsertView.do) | registration |
| `SEOUL_OPENAPI_KEY` | [서울 열린데이터광장](https://data.seoul.go.kr/) | registration |
| `SEOUL_SUBWAY_REALTIME_KEY` | [서울 TOPIS](https://data.seoul.go.kr/dataList/datasetView.do?infId=OA-12764&serviceKind=1&srvType=A) | separate registration |

</details>

Export the variable in your own terminal, or run `hanapi setup --key DATA_GO_KR_SERVICE_KEY` and enter the value at the hidden prompt. Setup verifies before saving to `~/.config/hanapi/keys.env` (0600). Environment variables win. Never paste a key into chat. `hanapi doctor --key DATA_GO_KR_SERVICE_KEY` probes FSC stock prices (15094808). It does not check weather access.

## Agents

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

## Reference

- `hanapi ask "질문"` routes questions offline. `hanapi search "질문" --top 3` ranks alternatives.
- `hanapi commands --json` lists argument and output schemas. `hanapi show krdata.stock` describes one command.
- `hanapi run ID --help` shows the arguments. `hanapi run krdata.stock --code 005930 --date 20261027` requests one KST trading date, not a real-time quote.
- `--fields items.name` projects fields and `--limit 3` bounds lists. Provider pagination still applies.
- `hanapi run law.search 포괄임금` searches statutes, court decisions and three kinds of interpretations and decisions at once; `--target prec` picks one. If one source fails, `status` is `partial` and `target_errors` names it. `--detail` adds the text of the first hit or of `--id`; if the API has none, `detail_error` says so and the hits stay.
- `--md` on the `law.*` commands prints a short Markdown citation instead of JSON, e.g. `hanapi run law.law --name 근로기준법 --article 60 --md`. Over MCP it comes back as `markdown`.
- Exit code 0 means an answer, 1 a failed call with `error.code` and `error.action`, 2 a wrong command line or ID. If the reader stops early (`hanapi commands | head`), hanapi ends quietly with 141.
- `hanapi doctor` checks all configured providers. Probes use quota. Inspect each status and `error.url` for access problems.

## Limits

- Local checks used macOS with Python 3.10 and 3.12. CI targets Ubuntu and macOS. Windows is untested.
- Keys, rate limits and update schedules vary by provider. Each data.go.kr dataset needs its own approval. An empty report does not mean zero.
- Food Safety Korea (식품의약품안전처 식품안전나라) requires its own key. Its API window is 06:00–19:00 KST. No CSV snapshots are distributed.
- Personal records, US FINRA accounts, notifications and dashboard cards are outside the CLI.
- MIT covers the code. Check each provider's data licence, including any KOGL attribution or noncommercial conditions, before reuse.

[Contributing](https://github.com/elfenomenokim/hanapi/blob/main/CONTRIBUTING.md) · After installation run `python -m unittest discover -s tests -v`.

[MIT license](https://github.com/elfenomenokim/hanapi/blob/main/LICENSE) · [Agent setup](https://github.com/elfenomenokim/hanapi/blob/main/AGENTS.md)

Unofficial; not affiliated with the listed providers.

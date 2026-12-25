# 명령어와 한계

[처음으로](https://github.com/elfenomenokim/hanapi/blob/main/README.ko.md) · [English](https://github.com/elfenomenokim/hanapi/blob/main/docs/commands.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/diagrams/query.dark.ko.png">
  <img src="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/diagrams/query.ko.png" width="560" alt="hanapi ask가 인증키나 통신 없이 내 컴퓨터에서 명령을 찾습니다. 지역, 날짜, 인증키를 확인하고 hanapi run을 실행하면 제공 기관 API를 조회해 JSON으로 돌려줍니다.">
</picture>

## 키 없이 해 보기

인증키나 인터넷 연결 없이 명령 목록을 보고, 법령 조문 검색법을 찾고, 경기데이터드림의 주차 관련 자료명을 확인해 보세요. 마지막 결과는 자료 이름입니다. 빈 주차 자리 수는 아닙니다.

```console
$ hanapi commands --fields id,title_ko --limit 2
{"commands": [{"id": "law.law", "title_ko": "법령 조문"}, {"id": "law.history", "title_ko": "법령 개정 연혁"}]}

$ hanapi search '근로기준법 60조' --top 1
{"matches": [{"id": "law.law", "title_ko": "법령 조문", "keys": ["LAW_GO_KR_OC"], "example": "hanapi run law.law --name '근로기준법' --article 60"}]}

$ hanapi run gg.search 주차 --rows 1 --fields items.name
{"ok": true, "source": "https://data.gg.go.kr/", "license": null, "items": [{"name": "장애인전용주차구역 위반 과태료 집계"}], "error": null}
```

## 날짜까지 맞춰 조회하기

```sh
hanapi ask "부산 내일 날씨랑 삼성전자 어제 종가 알려줘"
```

두 질문을 한 번에 넣으세요. 한국 날짜(`date_kst`), 없는 키(`missing_keys`), 신청 링크가 나옵니다. `executed: false`는 아직 조회하지 않았다는 뜻입니다. `run`의 지역과 종목을 확인한 뒤 명령을 실행하세요. `example`만 있다면 예시를 그대로 실행하지 말고 요청에 맞게 바꾸세요.

- 날씨: `--days 1`의 첫날은 오늘이 아니라 **내일**입니다. `daily[0].short_summary`를 보세요. 이 명령은 기상청 [단기예보](https://www.data.go.kr/data/15084084/openapi.do)와 [중기예보](https://www.data.go.kr/data/15059468/openapi.do)를 함께 조회합니다.
- 종가: 정확한 종목명이나 6자리 코드와 함께 `--date YYYYMMDD`를 지정하세요. [금융위원회 주식시세](https://www.data.go.kr/data/15094808/openapi.do)의 `latest_close[].date`가 어제인지 확인하세요. 휴장했거나 아직 공시하지 않았다면 다른 날의 가격으로 대신하지 마세요.

처음 쓰는 계정이라면 아래에서 인증키와 데이터셋별 승인을 먼저 준비하세요.

## 명령어

- `hanapi ask "질문"`: 질문별 명령을 찾습니다. 다른 후보는 `hanapi search "질문" --top 3`으로 확인하세요.
- `hanapi commands --json`: 전체 입력·출력 형식. 하나만 보려면 `hanapi show krdata.stock`을 쓰세요.
- `hanapi run ID --help`: 명령별 인수. `hanapi run krdata.stock --code 005930 --date 20261027`은 한국 날짜 기준 하루의 종가를 요청합니다. 실시간 호가는 아닙니다.
- `--fields items.name`은 필드를 고르고 `--limit 3`은 목록마다 최대 세 건을 보여 줍니다. 조회 페이지 수는 별도입니다.
- `hanapi run law.search 포괄임금`: 법령, 판례, 법령해석, 노동위원회 결정, 고용노동부 해석을 한 번에 찾습니다. 하나만 찾으려면 `--target prec`처럼 지정하세요. 일부가 실패하면 `status`가 `partial`이고 `target_errors`에 실패한 대상이 나옵니다. `--detail`은 첫 결과나 `--id`로 고른 결과의 본문을 덧붙입니다. API에 본문이 없으면 검색 결과는 그대로 두고 `detail_error`로 알려 줍니다.
- `law.*` 명령에 `--md`를 붙이면 JSON 대신 짧은 Markdown 인용문이 나옵니다. 예: `hanapi run law.law --name 근로기준법 --article 60 --md`. MCP에서는 `markdown` 항목으로 돌아옵니다.
- 종료 코드: 답이 있으면 0, 조회에 실패하면 1(`error.code`와 `error.action` 확인), 명령이나 ID가 잘못되면 2입니다. `hanapi commands | head`처럼 읽는 쪽이 먼저 끝나면 오류 문구 없이 141로 끝납니다.
- `hanapi doctor`는 키를 등록한 기관에 실제 요청을 보내므로 호출 한도를 씁니다. 실패하면 항목별 상태와 `error.url`을 확인하세요.

## 에이전트 연결 자세히

MCP를 쓰려면 추가 패키지를 설치하고, 쓰는 클라이언트에 해당하는 등록 명령만 실행하세요. 설치 후 PATH가 바뀌었다면 클라이언트를 다시 여세요.

```sh
uv tool install --force 'hanapi[mcp]'
# 또는: pipx install --force 'hanapi[mcp]'
# 또는: python -m pip install 'hanapi[mcp]'
claude mcp add --transport stdio hanapi -- hanapi mcp
codex mcp add hanapi -- hanapi mcp
```

표준 입출력으로 `search_commands(question)`, `run_command(command_id, args)`, `doctor(key=None)`를 호출합니다. 예를 들어 `gg.search`의 인수는 `["주차","--rows","1"]`처럼 나눠 보냅니다. MCP에서 키를 저장하거나 압축 파일을 저장할 수는 없습니다.

MCP 없이 CLI와 [스킬](https://github.com/elfenomenokim/hanapi/blob/main/SKILL.md)만 써도 됩니다. [소스 폴더](https://github.com/elfenomenokim/hanapi/blob/main/CONTRIBUTING.md#set-up)에서 아래 명령을 실행하면 Claude Code와 Codex 양쪽에 설치됩니다.

```sh
mkdir -p ~/.claude/skills/hanapi ~/.agents/skills/hanapi
cp SKILL.md ~/.claude/skills/hanapi/SKILL.md
cp SKILL.md ~/.agents/skills/hanapi/SKILL.md
```

## 비슷한 도구

- [공공데이터 렌즈](https://github.com/hike-lab/public-data-lens)는 공공데이터포털의 월별 목록에서 자료의 품질과 변경 이력을 비교할 때 적합합니다. hanapi는 지원하는 API에 직접 조회할 때 쓰세요.
- [Korea Data.go.kr MCP Servers](https://github.com/Koomook/data-go-mcp-servers)는 국민연금 사업장 정보나 나라장터처럼 필요한 분야의 MCP 서버만 골라 설치할 수 있습니다. hanapi는 여러 기관의 명령을 한 CLI나 MCP 서버에서 찾고 실행합니다.
- 파이썬에서 자료를 가공할 때는 [PublicDataReader](https://github.com/WooilJeong/PublicDataReader), 수정주가 이력은 [PyKrx](https://github.com/sharebook-kr/pykrx), 공시 목록을 조건별로 걸러 볼 때는 [OpenDartReader](https://github.com/FinanceData/OpenDartReader)도 살펴보세요.

## 한계

- 로컬에서는 macOS와 Python 3.10, 3.12로 확인했습니다. CI는 Ubuntu와 macOS에서 실행합니다. Windows는 확인하지 않았습니다.
- 기관마다 인증키, 승인 절차, 호출 한도와 갱신 시각이 다릅니다. 공공데이터포털은 데이터셋마다 승인받아야 합니다. 빈 결과를 0으로 해석하지 마세요.
- 식품의약품안전처 식품안전나라 자료는 API로만 조회합니다. 별도 키가 필요하며 제공 시간은 한국 시간 06~19시입니다. CSV 사본은 배포하지 않습니다.
- 개인 기록, 미국 FINRA 계정, 알림 발송과 화면용 카드 생성은 지원하지 않습니다.
- MIT 라이선스는 코드에 적용합니다. 자료를 다시 쓸 때는 제공 기관의 공공누리 유형, 출처 표시, 상업적 이용 조건을 확인하세요.

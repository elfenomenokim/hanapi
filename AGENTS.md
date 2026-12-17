# hanapi

## Set up for a user

1. In a POSIX terminal run `uname -s`, `git --version`, `python3 --version`
   and `uv --version`. Expect Darwin or Linux, Git, Python 3.10+ and/or uv.
   If Git is missing, install it with the user's package manager where permitted
   (e.g. `brew install git`). Without Git, use the archive URL below.
   If neither runtime is present, install uv for this user with
   `curl -LsSf https://astral.sh/uv/install.sh | sh`, then
   `export PATH="$HOME/.local/bin:$PATH"`. Run `uv python install 3.12`
   if Python is absent or too old.
2. Run `uv tool install git+https://github.com/elfenomenokim/hanapi.git`,
   then `export PATH="$(uv tool dir --bin):$PATH"`.
   For MCP use `uv tool install --force 'hanapi[mcp] @ git+https://github.com/elfenomenokim/hanapi.git'`.
   Without uv, run `python3 -m venv .venv`, `. .venv/bin/activate`, then
   `python -m pip install git+https://github.com/elfenomenokim/hanapi.git`.
   For either installer without Git, replace the whole `git+https://…git` URL
   with `https://github.com/elfenomenokim/hanapi/archive/refs/heads/main.zip`.
   Use `command -v hanapi` to find the executable for clients with another PATH.
3. Run `hanapi run gg.search 주차 --rows 1 --fields items.name`.
   Success is JSON with `"ok": true` and one Korean dataset title under `items`.
   This works offline. Stop here for keyless discovery. If the command is missing,
   check PATH and the active environment. Reinstall if a registry is missing.
4. For live weather and stock prices run
   `hanapi ask "부산 내일 날씨랑 삼성전자 어제 종가 알려줘"`.
   Check the two subjects, `date_kst`, `missing_keys` and `datasets`.
   The returned commands are suggestions, not results. If a key is present,
   skip account setup and check access in step 7.
5. Open [the portal](https://www.data.go.kr/) for the person. Only they sign in,
   confirm identity, agree to terms and approve a request in their name.
   Say: “공공데이터포털에 로그인해 주세요. 계정이 없으면 회원가입과 본인 인증을 먼저 마쳐 주세요.”
   For this example, open each [단기예보](https://www.data.go.kr/data/15084084/openapi.do),
   [중기예보](https://www.data.go.kr/data/15059468/openapi.do) and
   [주식시세정보](https://www.data.go.kr/data/15094808/openapi.do) page.
   Skip grants already active. Locate 활용신청 and 개발계정, and prepare the
   application with the actual intended use, never a fabricated one.
   Say: “단기예보, 중기예보, 주식시세정보는 각각 승인이 필요합니다. 신청 내용과 약관을 확인하고 동의하시면 각 건의 활용신청을 확정해 주세요.”
   One portal key is issued after approval; these are three grants, not three keys.
   See the [portal guide](https://www.data.go.kr/ugs/selectPublicDataUseGuideMetView.do).
6. Open an interactive local terminal at `hanapi setup --key DATA_GO_KR_SERVICE_KEY`.
   Say: “마이페이지에서 승인된 API의 일반 인증키를 복사해 터미널의 숨김 입력란에 직접 넣어 주세요. 채팅에 보내지 마세요.”
   Never read, log or screenshot a key. Setup verifies via FSC before saving in
   `~/.config/hanapi/keys.env` (0600). An environment variable overrides this file.
7. Run `hanapi doctor --key DATA_GO_KR_SERVICE_KEY`. Expect `status: ok` for FSC.
   Run `hanapi run krdata.weather 부산 --days 1` and check tomorrow's
   `daily[0].short_summary`. Use the stock command from step 4 and check
   `latest_close[].date`. If no price is published for the requested day,
   report that fact, not a different day's close.
   Missing key: check the process environment, then setup. Not registered:
   check that dataset's grant and activation time. A successful FSC probe
   does not prove either weather grant. On quota errors wait for reset.
   For partial results name the missing source; never interpret missing as zero.

## Working in the repo

- `hanapi/cli.py` handles discovery and dispatch; `hanapi/server.py` exposes
  three stdio tools. Keep credential setup and file export out of MCP.
- Provider implementations live in `hanapi/scripts/`, API metadata in
  `hanapi/specs/`, with command, dataset and key registries in `hanapi/`.
- Build with `uv build`. In a fresh virtual environment run
  `python -m pip install '.[mcp]'`, then `python -m unittest discover -s tests -v`.
  Reinstall after edits: the tests use the installed package.
- Run tests offline using mocks and temporary home directories. Never include
  keys, real personal records, private account metadata or probe logs.
- Keep both README examples synchronized with actual output.

## Code Review Rules

Report credential exposure, arbitrary command or file access, a query for the
wrong subject or KST date, broken package installs and missing data reported
as complete. Include the failing input with synthetic values and the smallest fix.

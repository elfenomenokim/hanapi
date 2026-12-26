<div align="center">

<img src="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/logo.svg" width="96" height="96" alt="hanapi 로고">

# hanapi

**날씨, 실거래가, 법령, 버스 도착. 공공데이터를 클로드에게 말로 물어보세요.**

[English](https://github.com/elfenomenokim/hanapi/blob/main/README.md) · [연결](#연결) · [인증키](https://github.com/elfenomenokim/hanapi/blob/main/docs/ko/keys.md) · [명령어](https://github.com/elfenomenokim/hanapi/blob/main/docs/ko/commands.md)

[![PyPI](https://img.shields.io/pypi/v/hanapi)](https://pypi.org/project/hanapi/) [![라이선스](https://img.shields.io/github/license/elfenomenokim/hanapi)](https://github.com/elfenomenokim/hanapi/blob/main/LICENSE)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/demo/dark.gif">
    <img src="https://raw.githubusercontent.com/elfenomenokim/hanapi/main/docs/demo/light.gif" width="880" alt="내일 부산 날씨를 묻고 최저·최고 기온과 강수 확률을 받는 화면">
  </picture>
</p>

이렇게 물어보면 됩니다.

- "내일 부산 추워? 비도 와?"
- "종로구 지난달 아파트 실거래가 정리해 줘"
- "연차가 며칠인지 근로기준법 조문으로 알려 줘"

날씨와 실거래가는 공공데이터포털 키, 법령은 [법제처 키](https://github.com/elfenomenokim/hanapi/blob/main/docs/ko/keys.md)가 필요합니다. 둘 다 무료입니다.

## 다른 점

- **어느 기관에 있는 자료인지 몰라도 됩니다.** 질문을 넣으면 105개 명령 중에서 맞는 것을 찾고, 내일이나 어제 같은 말도 한국 날짜로 바꿔 줍니다.
- **키 하나로 절반쯤 됩니다.** 105개 중 51개가 공공데이터포털 키 하나로 돌아갑니다. 날씨, 미세먼지, 실거래가, 버스, 병원, 공휴일이 여기 들어 있습니다.
- **키가 없으면 어디서 받는지 알려 줍니다.** 필요한 키 이름과 신청 페이지 주소가 같이 나옵니다.
- **출처가 남습니다.** 답에는 자료를 준 기관이나 주소와 이용 조건이 함께 나옵니다.

## 연결

**1. 연결합니다.** [uv](https://docs.astral.sh/uv/getting-started/installation/)가 필요합니다.

```sh
# 클로드 코드
claude mcp add --scope user hanapi -- uvx --from 'hanapi[mcp]' hanapi mcp

# 코덱스
codex mcp add hanapi -- uvx --from 'hanapi[mcp]' hanapi mcp
```

클로드 데스크톱은 설정 파일에 이렇게 넣고 앱을 다시 켭니다.

```json
{
  "mcpServers": {
    "hanapi": { "command": "uvx", "args": ["--from", "hanapi[mcp]", "hanapi", "mcp"] }
  }
}
```

**2. 키를 받습니다.** [공공데이터포털](https://www.data.go.kr/)에 가입하고, 쓰려는 자료에서 **활용신청**을 누르세요. 날씨는 [단기예보](https://www.data.go.kr/data/15084084/openapi.do)와 [중기예보](https://www.data.go.kr/data/15059468/openapi.do), 실거래가는 [아파트 매매](https://www.data.go.kr/data/15126469/openapi.do)입니다. 키는 하나로 같이 쓰지만 신청은 자료마다 해야 합니다.

**3. 키를 저장합니다.** 터미널에서 아래 줄을 그대로 실행하면 키를 넣으라고 나옵니다.

```sh
uvx hanapi setup --key DATA_GO_KR_SERVICE_KEY
```

입력한 키는 화면에 보이지 않고 내 컴퓨터에만 저장됩니다. 채팅창에는 붙여 넣지 마세요.

**4. 새 대화를 열고 물어보세요.** "내일 부산 날씨 어때?"

법령, 특허, 공시, 통계는 [기관별 키](https://github.com/elfenomenokim/hanapi/blob/main/docs/ko/keys.md)를 따로 받습니다. 터미널에서 직접 쓰려면 `uv tool install hanapi`나 `pipx install hanapi`로 설치하고 [명령어](https://github.com/elfenomenokim/hanapi/blob/main/docs/ko/commands.md)를 보세요.

## 알아 둘 것

- 질문을 명령과 맞추는 일은 내 컴퓨터에서 하고, 자료를 가져올 때만 기관에 접속합니다. 클로드나 코덱스로 쓰면 질문과 답은 그쪽에도 전달됩니다.
- 기관마다 하루 호출 수와 갱신 시각이 다릅니다. 빈 결과가 "없음"이나 0을 뜻하지는 않습니다.
- 주가는 하루 종가입니다. 실시간 시세가 아닙니다.
- 맥과 리눅스에서 확인했습니다. 윈도우에서는 설치하고 켜지는 것까지만 확인했습니다.
- 자료를 다시 쓸 때는 기관이 정한 출처 표시와 상업적 이용 조건을 확인하세요.

[전체 명령어와 한계](https://github.com/elfenomenokim/hanapi/blob/main/docs/ko/commands.md) · [비슷한 도구와 비교](https://github.com/elfenomenokim/hanapi/blob/main/docs/ko/commands.md#비슷한-도구) · [바뀐 점](https://github.com/elfenomenokim/hanapi/blob/main/CHANGELOG.md) · [기여](https://github.com/elfenomenokim/hanapi/blob/main/CONTRIBUTING.md)

---

도움이 됐다면 별 하나 눌러 주세요. 공공데이터 신청 화면에서 헤매는 사람이 찾기 쉬워집니다. 필요한 자료가 없으면 [이슈](https://github.com/elfenomenokim/hanapi/issues)로 알려 주세요.

[MIT](https://github.com/elfenomenokim/hanapi/blob/main/LICENSE) · 자료를 주는 기관과 관계없는 개인 프로젝트입니다.

# 인증키

[처음으로](https://github.com/elfenomenokim/hanapi/blob/main/README.ko.md) · [English](https://github.com/elfenomenokim/hanapi/blob/main/docs/keys.md)

`hanapi keys`로 아래 표의 원본인 `keys.json`을 확인할 수 있습니다. 기관 이름을 누르면 발급 안내가 열립니다. 공공데이터포털은 키 하나를 받더라도 **필요한 데이터셋마다 활용신청**을 해야 합니다.

| 환경 변수 | 발급 기관과 신청 링크 | 승인 방식 |
|---|---|---|
| `DATA_GO_KR_SERVICE_KEY` | [공공데이터포털](https://www.data.go.kr/ugs/selectPublicDataUseGuideMetView.do) | 데이터셋별 활용신청 |
| `ECOS_API_KEY` | [한국은행 ECOS](https://ecos.bok.or.kr/api/#/AuthKeyApply) | 가입 후 발급 |
| `FOODSAFETY_API_KEY` | [식품안전나라](https://www.foodsafetykorea.go.kr/api/openApiInfo.do) | 데이터셋별 활용신청 |
| `GG_OPENAPI_KEY` | [경기데이터드림](https://data.gg.go.kr/) | 가입 후 발급 |
| `ITS_API_KEY` | [국가교통정보센터](https://www.its.go.kr/) | 가입 후 발급 |
| `KIPRIS_API_KEY` | [KIPRIS Plus](https://plus.kipris.or.kr/portal/main/contents.do?menuNo=210165) | 제품별 승인 |
| `KOBIS_API_KEY` | [영화진흥위원회 KOBIS](https://www.kobis.or.kr/kobisopenapi/homepg/apiservice/searchServiceInfo.do) | 가입 후 발급 |
| `KOSIS_API_KEY` | [국가데이터처 KOSIS](https://kosis.kr/openapi/serviceUse/serviceUseUnityReg_01Detail.do) | 자동 승인 |
| `KRX_OPEN_API_AUTH_KEY` | [한국거래소](https://openapi.krx.co.kr/) | 기존 키만 사용 가능(신규 발급은 2026-12-25에 끝남), 2027-01-29 서비스 종료 |
| `LAW_GO_KR_OC` | [법제처](https://open.law.go.kr/LSO/openApi/cuAskList.do) | IP 등록 |
| `MAFRA_API_KEY` | [농림축산식품 공공데이터포털](https://data.mafra.go.kr/opendata/data/indexOpenDataDetail.do?data_id=20150827000000000464) | IP 등록 |
| `OPEN_DART_API_KEY` | [금융감독원 OpenDART](https://opendart.fss.or.kr/uss/umt/EgovMberInsertView.do) | 가입 후 발급 |
| `SEOUL_OPENAPI_KEY` | [서울 열린데이터광장](https://data.seoul.go.kr/) | 가입 후 발급 |
| `SEOUL_SUBWAY_REALTIME_KEY` | [서울 TOPIS](https://data.seoul.go.kr/dataList/datasetView.do?infId=OA-12764&serviceKind=1&srvType=A) | 별도 신청 |


터미널에서 환경 변수를 지정하거나 `hanapi setup --key DATA_GO_KR_SERVICE_KEY`를 실행한 다음 화면에 표시되지 않는 입력란에 키를 붙여 넣으세요. 확인한 값을 `~/.config/hanapi/keys.env`에 저장합니다(권한 0600). 환경 변수가 우선입니다. 키를 채팅에 붙여 넣지 마세요.

공공데이터포털 키를 처음 저장할 때 `status: unverified`가 나오면 저장은 됐고 확인만 못 한 것입니다. 확인에 쓰는 주식시세를 신청하지 않았기 때문일 수 있으니, 신청한 자료를 조회해 보세요.

`hanapi doctor --key DATA_GO_KR_SERVICE_KEY`는 금융위원회 주식시세(15094808)로 확인합니다. 이 검사를 통과해도 날씨 조회가 막힐 수 있습니다.

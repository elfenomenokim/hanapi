# API keys

[Back](https://github.com/elfenomenokim/hanapi/blob/main/README.md) · [한국어](https://github.com/elfenomenokim/hanapi/blob/main/docs/ko/keys.md)

`hanapi keys` reads the bundled `keys.json`. Follow an issuer link below. For data.go.kr, apply for **each dataset** as well. A doctor probe for one dataset never proves access to another.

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
| `KRX_OPEN_API_AUTH_KEY` | [한국거래소](https://openapi.krx.co.kr/) | existing keys only (no new keys since 2026-12-25), service ends 2027-01-29 |
| `LAW_GO_KR_OC` | [법제처](https://open.law.go.kr/LSO/openApi/cuAskList.do) | ip registration |
| `MAFRA_API_KEY` | [농림축산식품 공공데이터포털](https://data.mafra.go.kr/opendata/data/indexOpenDataDetail.do?data_id=20150827000000000464) | ip registration |
| `OPEN_DART_API_KEY` | [금융감독원 OpenDART](https://opendart.fss.or.kr/uss/umt/EgovMberInsertView.do) | registration |
| `SEOUL_OPENAPI_KEY` | [서울 열린데이터광장](https://data.seoul.go.kr/) | registration |
| `SEOUL_SUBWAY_REALTIME_KEY` | [서울 TOPIS](https://data.seoul.go.kr/dataList/datasetView.do?infId=OA-12764&serviceKind=1&srvType=A) | separate registration |


Export the variable in your own terminal, or run `hanapi setup --key DATA_GO_KR_SERVICE_KEY` and enter the value at the hidden prompt. Setup verifies before saving to `~/.config/hanapi/keys.env` (0600). Environment variables win. Never paste a key into chat. `hanapi doctor --key DATA_GO_KR_SERVICE_KEY` probes FSC stock prices (15094808). It does not check weather access.

If setup answers `status: unverified` for a first data.go.kr key, the key is saved but could not be checked. The check uses FSC stock prices, and the portal gives the same answer for a wrong key and for a key without access to that dataset. Query a dataset you applied for.

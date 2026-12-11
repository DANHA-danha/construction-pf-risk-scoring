"""API 키가 제대로 동작하는지, 응답 필드 이름이 뭔지 한 번에 확인.

실행: python src/00_check_apis.py
→ 각 API를 1건씩만 호출해서 성공 여부와 응답 키 목록을 출력.
  청약홈 키 이름이 config.APPLYHOME_FIELDS 와 다르면 config.py 를 고치면 됨.
"""
from common import config, get

ODCLOUD = "https://api.odcloud.kr/api"


def check(name, fn):
    print(f"\n■ {name}")
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        print(f"  ✗ 실패: {e}")


def dart():
    res = get("https://opendart.fss.or.kr/api/company.json",
              {"crtfc_key": config.DART_KEY, "corp_code": "00126380"})  # 삼성전자 (키 확인용 샘플)
    print(f"  status={res.get('status')} {res.get('message')}")
    print(f"  {res.get('corp_name')} / 업종코드 {res.get('induty_code')}")


def applyhome_detail():
    res = get(f"{ODCLOUD}/ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail",
              {"serviceKey": config.DATA_GO_KR_KEY, "page": 1, "perPage": 1})
    print(f"  전체 {res.get('totalCount'):,}건")
    row = res["data"][0]
    for k, v in row.items():
        print(f"    {k}: {v}")
    missing = [v for v in config.APPLYHOME_FIELDS.values() if v not in row]
    print("  ✓ config 필드 이름 일치" if not missing else f"  ⚠ config에 없는 키: {missing}")


def applyhome_competition():
    res = get(f"{ODCLOUD}/ApplyhomeInfoCmpetRtSvc/v1/getAPTLttotPblancCmpet",
              {"serviceKey": config.DATA_GO_KR_KEY, "page": 1, "perPage": 1})
    print(f"  전체 {res.get('totalCount'):,}건")
    row = res["data"][0]
    for k, v in row.items():
        print(f"    {k}: {v}")
    missing = [v for v in config.COMPETITION_FIELDS.values() if v not in row]
    print("  ✓ config 필드 이름 일치" if not missing else f"  ⚠ config에 없는 키: {missing}")


def ecos():
    url = (f"https://ecos.bok.or.kr/api/StatisticSearch/{config.ECOS_KEY}"
           "/json/kr/1/3/722Y001/M/202401/202403/0101000")  # 기준금리
    res = get(url)
    rows = res.get("StatisticSearch", {}).get("row", [])
    print(f"  기준금리 샘플: {[(r['TIME'], r['DATA_VALUE']) for r in rows]}" if rows else f"  응답: {res}")


def kosis():
    res = get("https://kosis.kr/openapi/statisticsSearch.do",
              {"method": "getList", "apiKey": config.KOSIS_KEY, "searchNm": "미분양",
               "format": "json", "jsonVD": "Y", "resultCount": 5})
    if isinstance(res, list):
        for r in res:
            print(f"    {r.get('ORG_ID')} / {r.get('TBL_ID')} / {r.get('TBL_NM')}")
    else:
        print(f"  응답: {res}")


if __name__ == "__main__":
    check("DART", dart)
    check("청약홈 분양정보", applyhome_detail)
    check("청약홈 경쟁률", applyhome_competition)
    check("ECOS 금리", ecos)
    check("KOSIS 미분양", kosis)

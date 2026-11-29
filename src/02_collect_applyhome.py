"""청약홈 APT 분양정보 + 경쟁률 전체 수집.

실행: python src/02_collect_applyhome.py
결과: data/raw/applyhome_detail.csv       (단지별: 위치, 시공사, 시행사, 공고일, 공급규모)
      data/raw/applyhome_competition.csv  (단지 × 주택형 × 순위별 접수건수·경쟁률)

청약홈 데이터는 한국부동산원이 청약 업무를 맡은 2020년 2월부터 있어요.
"""
import time

import pandas as pd

from common import config, get, require, save

ODCLOUD = "https://api.odcloud.kr/api"
ENDPOINTS = {
    "applyhome_detail": "ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail",
    "applyhome_competition": "ApplyhomeInfoCmpetRtSvc/v1/getAPTLttotPblancCmpet",
}
PER_PAGE = 1000


def fetch_all(path: str) -> pd.DataFrame:
    rows, page = [], 1
    while True:
        res = get(f"{ODCLOUD}/{path}",
                  {"serviceKey": config.DATA_GO_KR_KEY, "page": page, "perPage": PER_PAGE})
        batch = res.get("data", [])
        rows.extend(batch)
        total = res.get("totalCount", 0)
        print(f"    page {page}: 누적 {len(rows):,}/{total:,}")
        if not batch or len(rows) >= total:
            break
        page += 1
        time.sleep(0.2)
    return pd.DataFrame(rows)


def main():
    require(config.DATA_GO_KR_KEY, "DATA_GO_KR_KEY")
    for name, path in ENDPOINTS.items():
        print(f"■ {name}")
        df = fetch_all(path)
        save(df, config.RAW / f"{name}.csv")


if __name__ == "__main__":
    main()

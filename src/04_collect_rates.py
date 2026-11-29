"""금리 수집 (한국은행 ECOS) → 월 평균.

- 기준금리:            722Y001 / 0101000 (월)
- 국고채 3년:          817Y002 / 010200000 (일)
- 회사채 3년 AA-:      817Y002 / 010300000 (일)
- 회사채 3년 BBB-:     817Y002 / 010320000 (일)
→ 신용 스프레드 = 회사채 - 국고채  (시장이 기업 위험을 얼마나 무겁게 보는지)

실행: python src/04_collect_rates.py
결과: data/interim/rates_monthly.csv

※ 항목코드는 ECOS 개발 가이드의 '통계코드 검색'에서 한 번 확인하는 걸 추천해요.
"""
from datetime import date

import pandas as pd

from common import config, get, require, save

SERIES = {
    "base_rate": ("722Y001", "M", "0101000"),
    "ktb_3y": ("817Y002", "D", "010200000"),
    "corp_aa_3y": ("817Y002", "D", "010300000"),
    "corp_bbb_3y": ("817Y002", "D", "010320000"),
}


def fetch(stat, cycle, item) -> pd.Series:
    today = date.today()
    start = f"{config.START_YEAR}01" if cycle == "M" else config.START_DATE
    end = today.strftime("%Y%m") if cycle == "M" else today.strftime("%Y%m%d")
    url = (f"https://ecos.bok.or.kr/api/StatisticSearch/{config.ECOS_KEY}"
           f"/json/kr/1/100000/{stat}/{cycle}/{start}/{end}/{item}")
    rows = get(url).get("StatisticSearch", {}).get("row", [])
    s = pd.Series({r["TIME"]: float(r["DATA_VALUE"]) for r in rows})
    s.index = pd.to_datetime(s.index, format="%Y%m" if cycle == "M" else "%Y%m%d")
    return s.resample("MS").mean()


def main():
    require(config.ECOS_KEY, "ECOS_API_KEY")
    print("■ ECOS 금리")
    df = pd.DataFrame({name: fetch(*spec) for name, spec in SERIES.items()})
    df["spread_aa"] = df["corp_aa_3y"] - df["ktb_3y"]
    df["spread_bbb"] = df["corp_bbb_3y"] - df["ktb_3y"]
    df.index.name = "month"
    df = df.reset_index()
    df["ym"] = df["month"].dt.strftime("%Y%m")
    save(df.drop(columns="month").round(3), config.INTERIM / "rates_monthly.csv")


if __name__ == "__main__":
    main()

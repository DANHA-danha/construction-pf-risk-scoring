"""건설사 분기별 재무제표 수집 (DART 단일회사 전체 재무제표).

대상: data/interim/universe.csv 의 건설사
기간: 2015년 ~ 올해 (DART OpenAPI 재무정보는 2015년부터 제공)
보고서: 1분기(11013), 반기(11012), 3분기(11014), 사업보고서(11011)
연결재무제표(CFS)를 먼저 찾고, 없으면 별도재무제표(OFS)

실행: python src/06_collect_financials.py
결과: data/raw/dart_fs/        응답 원본 (회사_연도_보고서.json) → 끊겨도 이어받기
      data/interim/fs_long.csv 계정 단위 긴 표

호출 수: 69개사 × 12년 × 4개 ≈ 3,300번 (+별도재무제표 재시도). 하루 한도 2만 번 안이에요.
"""
from __future__ import annotations

import json
import time
from datetime import date

import pandas as pd

from common import config, get, require, save

URL = "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json"
REPORTS = {"11013": "Q1", "11012": "Q2", "11014": "Q3", "11011": "Q4"}
CACHE = config.RAW / "dart_fs"
CACHE.mkdir(exist_ok=True)
FS_START_YEAR = 2015


def fetch(corp_code: str, year: int, reprt: str) -> dict:
    path = CACHE / f"{corp_code}_{year}_{reprt}.json"
    if path.exists():
        return json.loads(path.read_text())
    res = {}
    for fs_div in ("CFS", "OFS"):
        res = get(URL, {"crtfc_key": config.DART_KEY, "corp_code": corp_code,
                        "bsns_year": str(year), "reprt_code": reprt, "fs_div": fs_div})
        time.sleep(0.08)
        if res.get("status") == "020":
            raise SystemExit("DART 하루 호출 한도 초과. 내일 다시 실행하면 이어서 받아요.")
        if res.get("status") == "000":
            res["fs_div"] = fs_div
            break
    # 정상(000)·데이터 없음(013)만 저장. 그 외 오류는 저장 안 해서 다음에 재시도
    if res.get("status") in ("000", "013"):
        path.write_text(json.dumps(res, ensure_ascii=False))
    return res


def main():
    require(config.DART_KEY, "DART_API_KEY")
    uni = pd.read_csv(config.INTERIM / "universe.csv", dtype=str)
    years = range(FS_START_YEAR, date.today().year + 1)
    total = len(uni) * len(years) * len(REPORTS)
    print(f"■ 재무제표 수집: {len(uni)}개사 × {len(years)}년 × 4개 보고서 = 최대 {total:,}건")

    rows, n = [], 0
    for _, c in uni.iterrows():
        got = 0
        for y in years:
            for reprt, q in REPORTS.items():
                n += 1
                res = fetch(c["corp_code"], y, reprt)
                if res.get("status") != "000":
                    continue
                got += 1
                for item in res["list"]:
                    item.update(corp_code=c["corp_code"], corp_name=c["corp_name"],
                                stock_code=c["stock_code"], year=y, quarter=q,
                                fs_div=res["fs_div"])
                    rows.append(item)
        print(f"  [{n:>5,}/{total:,}] {c['corp_name']}: 보고서 {got}개")

    df = pd.DataFrame(rows)
    keep = ["corp_code", "corp_name", "stock_code", "year", "quarter", "fs_div", "rcept_no",
            "sj_div", "account_id", "account_nm", "thstrm_amount", "thstrm_add_amount"]
    df = df[[k for k in keep if k in df.columns]]
    save(df, config.INTERIM / "fs_long.csv")


if __name__ == "__main__":
    main()

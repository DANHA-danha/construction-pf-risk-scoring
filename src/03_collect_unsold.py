"""시군구별 월간 미분양 주택 수집 (KOSIS, 국토교통부 미분양주택현황).

URL을 직접 만들 필요 없이 KOSIS 인증키만 있으면 돼요.

  1단계: 표 찾기
     python src/03_collect_unsold.py --search
     → '미분양'이 들어간 통계표 목록(기관ID, 표ID, 표 이름)을 보여주고
       '시군구'가 들어간 표를 자동으로 골라요.
  2단계: 받기
     python src/03_collect_unsold.py
     → 자동으로 고른 표(또는 .env 의 KOSIS_UNSOLD_TBL)를 월별로 나눠 받아요.
       (KOSIS는 한 번에 4만 셀까지만 줘서 나눠 받아야 해요)

결과: data/raw/unsold_raw.csv  (KOSIS 응답 그대로)
      data/interim/unsold.csv  (시도, 시군구, 연월, 미분양 호수)
"""
from __future__ import annotations
import argparse
import os
import time
from datetime import date

import pandas as pd

from common import SIDO_SHORT, config, get, require, save

SEARCH_URL = "https://kosis.kr/openapi/statisticsSearch.do"
DATA_URL = "https://kosis.kr/openapi/Param/statisticsParameterData.do"


def search_tables(keyword: str = "미분양") -> pd.DataFrame:
    res = get(SEARCH_URL, {"method": "getList", "apiKey": config.KOSIS_KEY,
                           "searchNm": keyword, "format": "json", "jsonVD": "Y",
                           "resultCount": 100})
    if not isinstance(res, list):
        raise SystemExit(f"검색 응답이 예상과 달라요: {res}")
    df = pd.DataFrame(res)
    cols = [c for c in ("ORG_ID", "TBL_ID", "TBL_NM", "ORG_NM", "STRT_PRD_DE", "END_PRD_DE") if c in df]
    return df[cols]


def pick_table(tables: pd.DataFrame) -> tuple[str, str, str]:
    """'시군구'와 '미분양'이 모두 들어간 표 중 국토교통부(116) 것을 우선."""
    name = tables["TBL_NM"].fillna("")
    cand = tables[name.str.contains("미분양") & name.str.contains("시군구|시·군·구|시,군,구")]
    if cand.empty:
        raise SystemExit("시군구 미분양 표를 자동으로 못 찾았어요. --search 결과를 보고 "
                         ".env 에 KOSIS_UNSOLD_TBL=기관ID,표ID 로 적어주세요.")
    mltm = cand[cand["ORG_ID"].astype(str) == "116"]
    row = (mltm if len(mltm) else cand).iloc[0]
    return str(row["ORG_ID"]), str(row["TBL_ID"]), str(row["TBL_NM"])


META_URL = "https://kosis.kr/openapi/statisticsData.do"


def fetch(org_id: str, tbl_id: str, ym: str, obj_l1: str = "ALL"):
    """한 달치 요청. 성공하면 list, 오류면 dict 반환."""
    return get(DATA_URL, {
        "method": "getList", "apiKey": config.KOSIS_KEY, "format": "json", "jsonVD": "Y",
        "orgId": org_id, "tblId": tbl_id, "prdSe": "M",
        "startPrdDe": ym, "endPrdDe": ym,
        "itmId": "ALL", "objL1": obj_l1, "objL2": "ALL", "objL3": "", "objL4": "",
        "objL5": "", "objL6": "", "objL7": "", "objL8": "",
    })


def obj_l1_codes(org_id: str, tbl_id: str) -> list[str]:
    """표의 첫 번째 분류(보통 시도) 코드 목록. 한 달치도 4만 셀을 넘을 때만 사용."""
    res = get(META_URL, {"method": "getMeta", "type": "ITM", "apiKey": config.KOSIS_KEY,
                         "orgId": org_id, "tblId": tbl_id, "format": "json", "jsonVD": "Y"})
    if not isinstance(res, list):
        raise SystemExit(f"표 구조 조회 실패: {res}")
    meta = pd.DataFrame(res)
    objs = meta[meta["OBJ_ID"] != "ITEM"]
    first = objs["OBJ_ID"].iloc[0]
    codes = objs.loc[objs["OBJ_ID"] == first, "ITM_ID"].astype(str).unique().tolist()
    print(f"    첫 번째 분류({first}) {len(codes)}개로 쪼개서 받아요")
    return codes


def months() -> list[str]:
    today = date.today()
    out = []
    for y in range(config.START_YEAR, today.year + 1):
        for m in range(1, 13):
            if (y, m) > (today.year, today.month):
                break
            out.append(f"{y}{m:02d}")
    return out


def fetch_all(org_id: str, tbl_id: str) -> list:
    rows, split_codes = [], None
    for ym in months():
        res = fetch(org_id, tbl_id, ym) if split_codes is None else None
        if isinstance(res, dict) and str(res.get("err")) == "31":   # 한 달치도 4만 셀 초과
            split_codes = obj_l1_codes(org_id, tbl_id)
        if split_codes is not None:
            res = []
            for code in split_codes:
                part = fetch(org_id, tbl_id, ym, code)
                if isinstance(part, list):
                    res.extend(part)
                time.sleep(0.2)
        if isinstance(res, dict):   # 아직 공표 안 된 달 등
            print(f"    {ym}: 건너뜀 ({res.get('errMsg', res)})")
            continue
        rows.extend(res)
        if ym.endswith("12") or ym == months()[-1]:
            print(f"    {ym[:4]}년까지 누적 {len(rows):,}행")
        time.sleep(0.3)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--search", action="store_true", help="미분양 통계표 목록만 보기")
    args = ap.parse_args()
    require(config.KOSIS_KEY, "KOSIS_API_KEY")

    if os.getenv("KOSIS_UNSOLD_TBL"):
        org_id, tbl_id = os.getenv("KOSIS_UNSOLD_TBL").split(",")
        tbl_nm = "(.env 지정)"
    else:
        tables = search_tables()
        if args.search:
            print(tables.to_string(index=False))
        org_id, tbl_id, tbl_nm = pick_table(tables)
    print(f"■ 사용할 표: {tbl_nm}  (orgId={org_id}, tblId={tbl_id})")
    if args.search:
        return

    rows = fetch_all(org_id, tbl_id)
    if not rows:
        raise SystemExit("받은 데이터가 없어요. --search 로 표를 확인해주세요.")
    raw = pd.DataFrame(rows)
    save(raw, config.RAW / "unsold_raw.csv")

    # KOSIS 공통 키: PRD_DE(기간), DT(값), C1_NM/C2_NM(분류), ITM_NM(항목)
    # 표에 따라 C1이 시도, C2가 시군구. 처음 한 번 unsold_raw.csv 를 열어 확인해주세요.
    df = pd.DataFrame({
        "ym": raw["PRD_DE"].astype(str).str[:6],
        "region_1": raw.get("C1_NM", pd.Series("", index=raw.index)),
        "region_2": raw.get("C2_NM", pd.Series("", index=raw.index)),
        "item": raw.get("ITM_NM", pd.Series("", index=raw.index)),
        "unsold": pd.to_numeric(raw["DT"], errors="coerce"),
    })
    df["sido"] = df["region_1"].map(lambda x: SIDO_SHORT.get(x, x))
    df["sigungu"] = df["region_2"].fillna("")
    print("  항목(ITM_NM) 종류:", df["item"].unique()[:10].tolist())
    save(df, config.INTERIM / "unsold.csv")


if __name__ == "__main__":
    main()
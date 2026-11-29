"""분석 대상 = 상장 건설사 목록 만들기.

1) DART 전체 기업 고유번호(corpCode.xml) 다운로드
2) 종목코드가 있는 회사(상장 또는 과거 상장)만 남김
3) 회사마다 company.json 으로 업종코드(KSIC)를 조회 → 41(종합건설)만 남김

실행: python src/01_build_universe.py
결과: data/interim/universe.csv

※ 생존 편향 주의
   이미 상장폐지된 회사는 DART 목록에서 종목코드가 비어 있을 수 있어요.
   그런데 우리가 맞히려는 '부실 기업'이 바로 그런 회사들이라,
   4주차에 KIND 상장폐지 목록을 보고 config.MANUAL_INCLUDE 에 직접 추가해야 해요.
"""
import io
import time
import xml.etree.ElementTree as ET
import zipfile

import pandas as pd

from common import config, get, require, save

CACHE = config.RAW / "dart_company_info.csv"   # 2,500번 넘게 호출하니 중간 결과 저장


def load_corp_codes() -> pd.DataFrame:
    content = get("https://opendart.fss.or.kr/api/corpCode.xml",
                  {"crtfc_key": config.DART_KEY}, as_json=False)
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        xml = z.read(z.namelist()[0])
    rows = [{c.tag: (c.text or "").strip() for c in item} for item in ET.fromstring(xml)]
    df = pd.DataFrame(rows)
    save(df, config.RAW / "dart_corp_codes.csv")
    return df


def fetch_company_info(corp_codes: list[str]) -> pd.DataFrame:
    done = pd.read_csv(CACHE, dtype=str) if CACHE.exists() else pd.DataFrame()
    seen = set(done["corp_code"]) if len(done) else set()
    todo = [c for c in corp_codes if c not in seen]
    print(f"  업종코드 조회: 남은 {len(todo):,}개 (이미 받은 {len(seen):,}개)")

    new_rows = []
    for i, code in enumerate(todo, 1):
        res = get("https://opendart.fss.or.kr/api/company.json",
                  {"crtfc_key": config.DART_KEY, "corp_code": code})
        if res.get("status") == "020":   # 호출 한도 초과
            print("  호출 한도 초과 → 여기까지 저장하고 중단. 내일 다시 실행하면 이어서 받아요.")
            break
        if res.get("status") == "000":
            new_rows.append({k: res.get(k, "") for k in
                             ("corp_code", "corp_name", "stock_code", "corp_cls",
                              "induty_code", "est_dt", "acc_mt")})
        time.sleep(0.1)
        if i % 200 == 0:
            print(f"    {i:,}/{len(todo):,}")
            pd.concat([done, pd.DataFrame(new_rows)]).to_csv(CACHE, index=False, encoding="utf-8-sig")

    out = pd.concat([done, pd.DataFrame(new_rows)], ignore_index=True)
    out.to_csv(CACHE, index=False, encoding="utf-8-sig")
    return out


def main():
    require(config.DART_KEY, "DART_API_KEY")
    print("■ DART 기업 목록 다운로드")
    corps = load_corp_codes()
    listed = corps[corps["stock_code"].str.len() > 0]
    print(f"  전체 {len(corps):,}개 중 종목코드 있는 회사 {len(listed):,}개")

    print("■ 업종코드 조회")
    info = fetch_company_info(listed["corp_code"].tolist())

    is_target = info["induty_code"].astype(str).str.startswith(config.TARGET_KSIC_PREFIXES)
    is_target |= info["corp_code"].isin(config.MANUAL_INCLUDE)
    is_target &= ~info["corp_code"].isin(config.MANUAL_EXCLUDE)
    universe = info[is_target].sort_values("corp_name").reset_index(drop=True)

    print(f"■ 대상 건설사 {len(universe)}개")
    print(universe[["corp_name", "stock_code", "induty_code"]].to_string(index=False))
    save(universe, config.INTERIM / "universe.csv")


if __name__ == "__main__":
    main()

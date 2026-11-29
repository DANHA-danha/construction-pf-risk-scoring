"""1주차 결과물: 시군구 × 월 지역 위험 지표 테이블.

입력: data/raw/applyhome_detail.csv, data/raw/applyhome_competition.csv,
      data/interim/unsold.csv, data/interim/rates_monthly.csv (없으면 건너뜀)
결과: data/interim/projects.csv        단지별 위치·시공사·1순위 경쟁률
      data/interim/constructor_names.csv  시공사 표기 목록 (4주차 매칭 준비)
      data/processed/region_month.csv   시군구 × 월 지표

실행: python src/05_build_region_month.py
"""
import re

import pandas as pd

from common import config, save, split_region

A, C = config.APPLYHOME_FIELDS, config.COMPETITION_FIELDS


def build_projects() -> pd.DataFrame:
    detail = pd.read_csv(config.RAW / "applyhome_detail.csv", dtype=str)
    comp = pd.read_csv(config.RAW / "applyhome_competition.csv", dtype=str)

    # 1순위만, 주택형별 공급세대는 거주지역 구분 때문에 중복될 수 있어 주택형당 1번만 셈
    comp = comp[comp[C["rank"]].astype(str).str.strip() == "1"].copy()
    for col in ("supply", "applicants"):
        comp[C[col]] = pd.to_numeric(comp[C[col]], errors="coerce")
    supply = comp.drop_duplicates([C["house_id"], C["house_type"]]) \
        .groupby(C["house_id"])[C["supply"]].sum()
    applicants = comp.groupby(C["house_id"])[C["applicants"]].sum()
    rate = (applicants / supply).rename("rank1_rate")

    p = detail.rename(columns={v: k for k, v in A.items()})[list(A)]
    p[["sido", "sigungu"]] = p["address"].apply(lambda x: pd.Series(split_region(x)))
    p["notice_date"] = pd.to_datetime(p["notice_date"], errors="coerce")
    p["ym"] = p["notice_date"].dt.strftime("%Y%m")
    p["total_supply"] = pd.to_numeric(p["total_supply"], errors="coerce")
    p = p.merge(rate, left_on="house_id", right_index=True, how="left")
    p["undersubscribed"] = (p["rank1_rate"] < 1).astype(int)
    return p


def constructor_names(p: pd.DataFrame) -> pd.DataFrame:
    """'현대건설(주), 현대엔지니어링' 같은 공동시공을 쪼개고 표기별로 집계."""
    names = (p["constructor"].dropna()
             .str.split(r"[,/·&]|\s및\s")
             .explode().str.strip())
    names = names[names != ""]
    clean = names.map(lambda s: re.sub(r"\(주\)|㈜|주식회사|\s", "", s))
    out = (pd.DataFrame({"raw": names, "clean": clean})
           .groupby(["clean", "raw"]).size().rename("n_projects").reset_index()
           .sort_values("n_projects", ascending=False))
    return out


def build_region_month(p: pd.DataFrame) -> pd.DataFrame:
    p = p.dropna(subset=["ym"])
    p["w_applicants"] = p["rank1_rate"] * p["total_supply"]
    g = p.groupby(["sido", "sigungu", "ym"])
    rm = pd.DataFrame({
        "n_projects": g.size(),
        "supply_households": g["total_supply"].sum(),
        "avg_rank1_rate": g["w_applicants"].sum() / g["total_supply"].sum(),
        "undersub_share": g["undersubscribed"].mean(),
    }).reset_index()

    unsold_path = config.INTERIM / "unsold.csv"
    if unsold_path.exists():
        u = pd.read_csv(unsold_path, dtype={"ym": str})
        u = u.groupby(["sido", "sigungu", "ym"], as_index=False)["unsold"].sum()
        rm = rm.merge(u, on=["sido", "sigungu", "ym"], how="outer")
        matched = rm["unsold"].notna() & rm["n_projects"].notna()
        print(f"  미분양 매칭: 분양 있는 시군구-월 중 {matched.sum():,}건 연결")
    rates_path = config.INTERIM / "rates_monthly.csv"
    if rates_path.exists():
        rm = rm.merge(pd.read_csv(rates_path, dtype={"ym": str}), on="ym", how="left")

    rm[["n_projects", "supply_households"]] = rm[["n_projects", "supply_households"]].fillna(0)
    return rm.sort_values(["sido", "sigungu", "ym"]).round(3)


def main():
    print("■ 단지 테이블")
    p = build_projects()
    save(p, config.INTERIM / "projects.csv")
    print(f"  시공사 비어 있는 단지: {p['constructor'].isna().mean():.1%}")

    print("■ 시공사 표기 목록")
    save(constructor_names(p), config.INTERIM / "constructor_names.csv")

    print("■ 시군구 × 월 지표")
    save(build_region_month(p), config.PROCESSED / "region_month.csv")


if __name__ == "__main__":
    main()

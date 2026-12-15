"""4주차 마무리: 청약 시공사 ↔ 상장 건설사 매칭 + 건설사별 '현장 노출도' 피처.

입력: data/interim/projects.csv, data/interim/universe.csv, data/processed/region_month.csv
결과: data/interim/constructor_match.csv      시공사 표기별 매칭 결과 (검수용)
      data/processed/constructor_exposure.csv 건설사 × 월 분양 피처

매칭 순서
  1) 이름 정리: (주)·㈜·주식회사·공백 제거, 영문 약자는 한글 발음으로 (GS → 지에스)
  2) 별칭 표(ALIASES): 사명 변경·약칭
  3) 정확히 같은 이름
  4) 포함 관계 (상장사 이름이 4글자 이상일 때만 — '신한', '서한' 같은 짧은 이름 오매칭 방지)

피처 (매월 말 기준, 그 시점까지 공고된 단지만 사용)
  recent_projects     최근 12개월 신규 분양 단지 수 (공동시공은 지분 1/n)
  recent_supply       최근 12개월 분양 세대 수
  recent_rank1_rate   최근 12개월 1순위 평균 경쟁률 (세대 가중)
  recent_undersub     최근 12개월 1순위 미달 단지 비율
  exp_unsold          최근 36개월 분양 현장 지역의 미분양 (세대 가중 평균, 1개월 시차)
  exp_unsold_chg12    위 지역 미분양의 12개월 증가량
  ※ 36개월 = 분양 후 준공까지 대략의 공사 기간. 미분양 통계는 다음 달 말 발표라 1개월 시차.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from common import config, save

LETTERS = {"A": "에이", "B": "비", "C": "씨", "D": "디", "E": "이", "F": "에프", "G": "지",
           "H": "에이치", "I": "아이", "J": "제이", "K": "케이", "L": "엘", "M": "엠", "N": "엔",
           "O": "오", "P": "피", "Q": "큐", "R": "알", "S": "에스", "T": "티", "U": "유",
           "V": "브이", "W": "더블유", "X": "엑스", "Y": "와이", "Z": "지"}

# 별칭: 청약 공고에 나오는 표기(정리 후) → 상장사 이름(정리 후). 검수하면서 추가하세요.
ALIASES = {
    "현대산업개발": "아이파크현대산업개발",
    "에이치디씨현대산업개발": "아이파크현대산업개발",
    "에이치디씨아이파크": "아이파크현대산업개발",
    "한라": "에이치엘디앤아이한라",
    "디엘이앤씨": "디엘이앤씨",
    "대림산업": "디엘이앤씨",          # 2021년 분할 전 건설부문 → 근사 처리 (README에 한계로 기록)
    "케이씨씨건설": "케이씨씨건설",
    "에스지씨이앤씨": "에스지씨이앤씨",
    "에이치제이중공업": "에이치제이중공업",
    "한진중공업": "에이치제이중공업",
}
SUFFIX = r"\(주\)|㈜|주식회사|\(유\)|유한회사|\s|\.|,"


def clean(name: str) -> str:
    s = re.sub(SUFFIX, "", str(name)).upper()
    s = re.sub(r"[A-Z]", lambda m: LETTERS[m.group()], s)
    return re.sub(r"[()\[\]&·]", "", s)


def split_constructors(s: str) -> list[str]:
    parts = re.split(r"[,/·&]|\s및\s|\s외\s", str(s))
    return [p.strip() for p in parts if p.strip() and p.strip().lower() != "nan"]


def match_table(projects: pd.DataFrame, uni: pd.DataFrame) -> pd.DataFrame:
    uni = uni.assign(clean=uni["corp_name"].map(clean))
    by_clean = dict(zip(uni["clean"], uni["corp_code"]))
    names = uni.set_index("corp_code")["corp_name"].to_dict()
    raw = projects["constructor"].dropna().map(split_constructors).explode().dropna()
    rows = []
    for r, n in raw.value_counts().items():
        c = clean(r)
        code, how = None, "없음"
        if c in ALIASES and ALIASES[c] in by_clean:
            code, how = by_clean[ALIASES[c]], "별칭"
        elif c in by_clean:
            code, how = by_clean[c], "정확"
        else:
            hits = [u for u in by_clean if len(u) >= 4 and u in c]
            if len(hits) == 1:
                code, how = by_clean[hits[0]], "포함"
        rows.append({"raw": r, "clean": c, "n_projects": n, "method": how,
                     "corp_code": code, "corp_name": names.get(code)})
    return pd.DataFrame(rows)


def exposure(projects: pd.DataFrame, match: pd.DataFrame, rm: pd.DataFrame) -> pd.DataFrame:
    m = dict(zip(match["raw"], match["corp_code"]))
    p = projects.dropna(subset=["constructor", "ym"]).copy()
    p["parts"] = p["constructor"].map(split_constructors)
    p["share"] = 1 / p["parts"].str.len()
    p = p.explode("parts")
    p["corp_code"] = p["parts"].map(m)
    p = p.dropna(subset=["corp_code"])
    p["t"] = pd.to_datetime(p["ym"].astype(str), format="%Y%m").dt.to_period("M")
    p["w"] = p["share"] * p["total_supply"].fillna(0)

    u = rm[["sido", "sigungu", "ym", "unsold"]].dropna()
    u["t"] = pd.to_datetime(u["ym"].astype(str), format="%Y%m").dt.to_period("M")
    unsold = u.set_index(["sido", "sigungu", "t"])["unsold"]

    months = pd.period_range(p["t"].min(), rm["ym"].astype(str).max()[:4] + "-" + rm["ym"].astype(str).max()[4:6], freq="M")
    out = []
    for code, g in p.groupby("corp_code"):
        for t in months:
            rec = g[(g["t"] > t - 12) & (g["t"] <= t)]
            act = g[(g["t"] > t - 36) & (g["t"] <= t)]
            row = {"corp_code": code, "ym": t.strftime("%Y%m"),
                   "recent_projects": rec["share"].sum(),
                   "recent_supply": rec["w"].sum(),
                   "recent_rank1_rate": np.average(rec["rank1_rate"], weights=rec["w"])
                   if rec["rank1_rate"].notna().any() and rec.loc[rec["rank1_rate"].notna(), "w"].sum() > 0 else np.nan,
                   "recent_undersub": rec["undersubscribed"].mean() if len(rec) else np.nan}
            if len(act):
                keys_now = list(zip(act["sido"], act["sigungu"], [t - 1] * len(act)))
                keys_ago = list(zip(act["sido"], act["sigungu"], [t - 13] * len(act)))
                now = unsold.reindex(keys_now).to_numpy()
                ago = unsold.reindex(keys_ago).to_numpy()
                w = act["w"].to_numpy()
                ok = ~np.isnan(now) & (w > 0)
                row["exp_unsold"] = np.average(now[ok], weights=w[ok]) if ok.any() else np.nan
                ok2 = ok & ~np.isnan(ago)
                row["exp_unsold_chg12"] = np.average(now[ok2] - ago[ok2], weights=w[ok2]) if ok2.any() else np.nan
                row["active_regions"] = act[["sido", "sigungu"]].drop_duplicates().shape[0]
            out.append(row)
    return pd.DataFrame(out)


def main():
    projects = pd.read_csv(config.INTERIM / "projects.csv", dtype={"ym": str})
    uni = pd.read_csv(config.INTERIM / "universe.csv", dtype=str)
    rm = pd.read_csv(config.PROCESSED / "region_month.csv", dtype={"ym": str})

    print("■ 시공사 매칭")
    match = match_table(projects, uni)
    save(match, config.INTERIM / "constructor_match.csv")
    summ = match.groupby("method")["n_projects"].agg(["count", "sum"])
    summ.columns = ["표기 수", "단지 수"]
    print(summ.to_string())
    hit = match.dropna(subset=["corp_code"])
    print(f"\n  매칭된 상장 건설사: {hit['corp_code'].nunique()}개")
    print(hit.groupby("corp_name")["n_projects"].sum().sort_values(ascending=False).to_string())
    print("\n  매칭 안 된 표기 상위 15 (상장사인데 빠진 게 있으면 ALIASES에 추가):")
    print(match[match["method"] == "없음"].head(15)[["raw", "n_projects"]].to_string(index=False))

    print("\n■ 건설사별 현장 노출도")
    exp = exposure(projects, match, rm)
    exp = exp.round(4)
    save(exp, config.PROCESSED / "constructor_exposure.csv")


if __name__ == "__main__":
    main()

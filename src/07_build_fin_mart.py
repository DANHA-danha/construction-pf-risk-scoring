"""재무 마트: 건설사 × 분기 재무비율 테이블.

입력: data/interim/fs_long.csv
결과: data/processed/fin_quarterly.csv

핵심 원칙 (point-in-time)
  base_date  = 재무제표 기준일 (예: 2024Q1 → 2024-03-31)
  avail_date = 실제 공시일 (접수번호 앞 8자리). 예측 시점에는 avail_date 이전 것만 사용.

손익·현금흐름은 분기 보고서마다 '연초부터 누적'이라서
최근 4개 분기 합계(TTM)로 바꿔서 씀:  TTM = 올해 누적 + 작년 연간 - 작년 같은 분기 누적
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from common import config, save

# 계정 찾기: (표준 계정ID 후보, 계정명 패턴(정규식, 띄어쓰기 제거 후 비교), 재무제표 구분)
# 회사마다 계정ID를 다르게 쓰는 경우가 있어 이름으로 한 번 더 찾음
ACCOUNTS = {
    "assets":        (["ifrs-full_Assets"], [r"자산총계"], ["BS"]),
    "liabilities":   (["ifrs-full_Liabilities"], [r"부채총계"], ["BS"]),
    "equity":        (["ifrs-full_Equity"], [r"자본총계"], ["BS"]),
    "cur_assets":    (["ifrs-full_CurrentAssets"], [r"유동자산(합계)?"], ["BS"]),
    "cur_liab":      (["ifrs-full_CurrentLiabilities"], [r"유동부채(합계)?"], ["BS"]),
    "cash":          (["ifrs-full_CashAndCashEquivalents"], [r"현금및현금성자산"], ["BS"]),
    "st_borrow":     (["ifrs-full_ShorttermBorrowings"], [r"단기차입금", r"단기차입부채"], ["BS"]),
    "receivables":   (["ifrs-full_TradeAndOtherCurrentReceivables", "dart_ShortTermTradeReceivable"],
                      [r"매출채권(및기타(유동)?채권)?", r"공사미수금", r"매출채권및공사미수금"], ["BS"]),
    "contract_assets": (["ifrs-full_CurrentContractAssets", "ifrs-full_ContractAssets"],
                        [r"(유동)?계약자산", r"미청구공사(\(계약자산\))?"], ["BS"]),
    "revenue":       (["ifrs-full_Revenue"], [r"매출액?", r"수익\(매출액\)", r"영업수익", r"매출및지분법손익"], ["IS", "CIS"]),
    "op_income":     (["dart_OperatingIncomeLoss"], [r"영업이익(\(손실\))?", r"영업손익", r"영업손실"], ["IS", "CIS"]),
    "finance_cost":  (["ifrs-full_FinanceCosts"], [r"금융비용", r"금융원가", r"이자비용"], ["IS", "CIS"]),
    # 분기·반기 보고서는 '분기순이익', '반기순이익'으로 적음
    "net_income":    (["ifrs-full_ProfitLoss"], [r"(당기|분기|반기)순(이익|손실|손익)(\(손실\))?"], ["IS", "CIS"]),
    "op_cf":         (["ifrs-full_CashFlowsFromUsedInOperatingActivities"],
                      [r"영업활동(으로인한)?현금흐름", r"영업활동으로인한순현금흐름"], ["CF"]),
}
FLOW = ["revenue", "op_income", "finance_cost", "net_income", "op_cf"]
QEND = {"Q1": "-03-31", "Q2": "-06-30", "Q3": "-09-30", "Q4": "-12-31"}
QNUM = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}


def to_num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(",", "").str.strip()
                         .replace({"": np.nan, "nan": np.nan, "-": np.nan}), errors="coerce")


def pick_accounts(fs: pd.DataFrame) -> pd.DataFrame:
    fs = fs.copy()
    fs["nm"] = fs["account_nm"].astype(str).str.replace(r"\s", "", regex=True)
    # 손익: 분기보고서는 누적값이 thstrm_add_amount, 사업보고서·1분기는 thstrm_amount
    # 현금흐름: 분기보고서도 thstrm_amount 가 누적
    amt = to_num(fs["thstrm_amount"])
    add = to_num(fs["thstrm_add_amount"]) if "thstrm_add_amount" in fs else pd.Series(np.nan, index=fs.index)
    is_pl = fs["sj_div"].isin(["IS", "CIS"])
    fs["value"] = np.where(is_pl & add.notna(), add, amt)

    out = []
    for key, (ids, names, sj) in ACCOUNTS.items():
        sub = fs[fs["sj_div"].isin(sj)]
        hit = sub[sub["account_id"].isin(ids)]
        # ID로 못 찾은 보고서만 이름으로 보충
        found = set(hit["rcept_no"])
        rest = sub[~sub["rcept_no"].isin(found)]
        pattern = "|".join(f"(?:{n})" for n in names)
        by_name = rest[rest["nm"].str.fullmatch(pattern, na=False)]
        m = pd.concat([hit, by_name])
        # 같은 보고서에 여러 줄이면 첫 줄(보통 합계 줄)
        m = m.drop_duplicates(["corp_code", "year", "quarter"])
        out.append(m.assign(account=key)[["corp_code", "corp_name", "year", "quarter",
                                         "fs_div", "rcept_no", "account", "value"]])
    return pd.concat(out)


def build(fs: pd.DataFrame) -> pd.DataFrame:
    long = pick_accounts(fs)
    wide = long.pivot_table(index=["corp_code", "corp_name", "year", "quarter", "fs_div", "rcept_no"],
                            columns="account", values="value", aggfunc="first").reset_index()
    for key in ACCOUNTS:            # 하나도 못 찾은 계정도 빈 칸으로 만들어둠
        if key not in wide:
            wide[key] = np.nan
    wide["qn"] = wide["quarter"].map(QNUM)
    wide = wide.sort_values(["corp_code", "year", "qn"])

    # 누적(YTD) → TTM
    for col in FLOW:
        if col not in wide:
            wide[col] = np.nan
        annual_prev = wide.set_index(["corp_code", "year", "qn"])[col]
        key_prev_annual = list(zip(wide["corp_code"], wide["year"] - 1, [4] * len(wide)))
        key_prev_same = list(zip(wide["corp_code"], wide["year"] - 1, wide["qn"]))
        a = annual_prev.reindex(key_prev_annual).to_numpy()
        p = annual_prev.reindex(key_prev_same).to_numpy()
        ytd = wide[col].to_numpy()
        wide[f"{col}_ttm"] = np.where(wide["qn"] == 4, ytd, ytd + a - p)

    w = wide
    safe = lambda a, b: a / b.where(b.abs() > 0)  # 0으로 나누기 방지
    w["debt_ratio"] = safe(w["liabilities"], w["equity"])               # 부채비율
    w["current_ratio"] = safe(w["cur_assets"], w["cur_liab"])           # 유동비율
    w["interest_coverage"] = safe(w["op_income_ttm"], w["finance_cost_ttm"])  # 이자보상배율(금융비용 기준)
    w["op_margin"] = safe(w["op_income_ttm"], w["revenue_ttm"])         # 영업이익률
    w["ocf_to_liab"] = safe(w["op_cf_ttm"], w["liabilities"])           # 영업현금흐름 / 부채
    w["st_borrow_to_assets"] = safe(w["st_borrow"], w["assets"])        # 단기차입금 비중
    w["receivable_days"] = safe(w["receivables"].fillna(0) + w["contract_assets"].fillna(0),
                                w["revenue_ttm"]) * 365                 # 매출채권+계약자산 회전일수
    w["cash_to_cur_liab"] = safe(w["cash"], w["cur_liab"])              # 현금 / 유동부채
    w["capital_impaired"] = (w["equity"] <= 0).astype(int)              # 완전자본잠식

    w["base_date"] = pd.to_datetime(w["year"].astype(str) + w["quarter"].map(QEND))
    w["avail_date"] = pd.to_datetime(w["rcept_no"].astype(str).str[:8], format="%Y%m%d", errors="coerce")
    w["lag_days"] = (w["avail_date"] - w["base_date"]).dt.days
    return w.drop(columns="qn")


def main():
    fs = pd.read_csv(config.INTERIM / "fs_long.csv", dtype=str)
    fs["year"] = fs["year"].astype(int)
    print(f"■ 재무 마트: {fs['corp_code'].nunique()}개사, {len(fs):,}줄")
    mart = build(fs)
    num = mart.select_dtypes("number").columns
    mart[num] = mart[num].round(4)

    print("  계정별 채워진 비율 (낮으면 ACCOUNTS 이름 후보 추가):")
    for k in ACCOUNTS:
        print(f"    {k:16s} {mart[k].notna().mean():6.1%}")
    print(f"  공시까지 걸린 날 (중앙값): {mart['lag_days'].median():.0f}일")
    save(mart, config.PROCESSED / "fin_quarterly.csv")


if __name__ == "__main__":
    main()
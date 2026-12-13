"""시장 데이터: 건설사 일별 주가 → 월말 기준 시장 신호 피처.

데이터 출처: pykrx(한국거래소) → 안 되면 FinanceDataReader
실행: python src/08_collect_market.py
결과: data/raw/prices/{종목코드}.csv   일별 주가 (끊겨도 이어받기)
      data/processed/market_monthly.csv 건설사 × 월말 피처

피처 (모두 그 달 말일까지의 주가만 사용 → point-in-time)
  vol_3m        최근 63거래일 일간수익률 표준편차 × √252 (연환산 변동성)
  drawdown_1y   최근 252거래일 최고가 대비 현재가 (-0.6 = 고점 대비 60% 하락)
  ret_6m        최근 126거래일 수익률
  zero_vol_3m   최근 63거래일 중 거래량 0인 날 비율 (거래정지 신호)
  mcap          월말 시가총액 (pykrx에서 받을 수 있을 때만)
"""
from __future__ import annotations

import time
from datetime import date

import numpy as np
import pandas as pd

from common import config, save

PRICES = config.RAW / "prices"
PRICES.mkdir(exist_ok=True)
START = "20150101"


def fetch_pykrx(code: str, end: str) -> pd.DataFrame:
    from pykrx import stock
    px = stock.get_market_ohlcv_by_date(START, end, code)
    if px is None or px.empty:
        return pd.DataFrame()
    px = px.rename(columns={"종가": "close", "거래량": "volume"})[["close", "volume"]]
    try:
        cap = stock.get_market_cap_by_date(START, end, code)
        px["mcap"] = cap["시가총액"].reindex(px.index)
    except Exception:  # noqa: BLE001
        px["mcap"] = np.nan
    return px


def fetch_fdr(code: str, end: str) -> pd.DataFrame:
    import FinanceDataReader as fdr
    px = fdr.DataReader(code, START[:4] + "-01-01", f"{end[:4]}-{end[4:6]}-{end[6:]}")
    if px is None or px.empty:
        return pd.DataFrame()
    px = px.rename(columns={"Close": "close", "Volume": "volume"})[["close", "volume"]]
    px["mcap"] = np.nan
    return px


def load_prices(code: str) -> pd.DataFrame:
    path = PRICES / f"{code}.csv"
    if path.exists():
        return pd.read_csv(path, index_col=0, parse_dates=True)
    end = date.today().strftime("%Y%m%d")
    px = pd.DataFrame()
    for fn in (fetch_pykrx, fetch_fdr):
        try:
            px = fn(code, end)
        except Exception as e:  # noqa: BLE001
            print(f"    {fn.__name__} 실패: {str(e)[:60]}")
        if not px.empty:
            break
    px.index.name = "date"
    px.to_csv(path)   # 빈 결과도 저장해서 다음에 다시 안 부름
    time.sleep(0.5)
    return px


def monthly_features(px: pd.DataFrame) -> pd.DataFrame:
    px = px.sort_index()
    px = px[px["close"] > 0]
    if len(px) < 30:
        return pd.DataFrame()
    r = np.log(px["close"]).diff()
    f = pd.DataFrame(index=px.index)
    f["close"] = px["close"]
    f["vol_3m"] = r.rolling(63, min_periods=40).std() * np.sqrt(252)
    f["drawdown_1y"] = px["close"] / px["close"].rolling(252, min_periods=60).max() - 1
    f["ret_6m"] = px["close"] / px["close"].shift(126) - 1
    f["zero_vol_3m"] = (px["volume"] == 0).astype(float).rolling(63, min_periods=20).mean()
    f["mcap"] = px.get("mcap")
    # 각 달의 마지막 거래일 값 = 그 달 말 기준 피처
    m = f.groupby(f.index.to_period("M")).tail(1).copy()
    m["ym"] = m.index.strftime("%Y%m")
    m["last_trade_date"] = m.index.strftime("%Y-%m-%d")
    return m.reset_index(drop=True)


def main():
    uni = pd.read_csv(config.INTERIM / "universe.csv", dtype=str)
    print(f"■ 주가 수집: {len(uni)}개사")
    out = []
    for i, c in uni.iterrows():
        px = load_prices(c["stock_code"])
        m = monthly_features(px) if not px.empty else pd.DataFrame()
        print(f"  [{i + 1:>2}/{len(uni)}] {c['corp_name']}: 거래일 {len(px):,} / 월 {len(m)}")
        if not m.empty:
            m.insert(0, "corp_code", c["corp_code"])
            m.insert(1, "corp_name", c["corp_name"])
            m.insert(2, "stock_code", c["stock_code"])
            out.append(m)
    df = pd.concat(out, ignore_index=True)
    num = df.select_dtypes("number").columns
    df[num] = df[num].round(4)
    print(f"  시가총액 채워진 비율: {df['mcap'].notna().mean():.0%}")
    save(df, config.PROCESSED / "market_monthly.csv")


if __name__ == "__main__":
    main()

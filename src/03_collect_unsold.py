"""시군구별 월간 미분양 주택 수집 (KOSIS, 국토교통부 미분양주택현황).

KOSIS는 통계표마다 URL을 직접 만들어서 쓰는 방식이라,
README의 'KOSIS URL 만들기' 순서대로 URL을 만든 뒤 .env 의 KOSIS_UNSOLD_URL 에 넣어주세요.

실행: python src/03_collect_unsold.py
결과: data/raw/unsold_raw.csv      (KOSIS 응답 그대로)
      data/interim/unsold.csv      (시도, 시군구, 연월, 미분양 호수)
"""
import pandas as pd

from common import SIDO_SHORT, config, get, require, save


def main():
    require(config.KOSIS_UNSOLD_URL, "KOSIS_UNSOLD_URL")
    print("■ KOSIS 미분양")
    res = get(config.KOSIS_UNSOLD_URL)
    if not isinstance(res, list):
        raise SystemExit(f"예상과 다른 응답이에요: {res}")
    raw = pd.DataFrame(res)
    save(raw, config.RAW / "unsold_raw.csv")

    # KOSIS 공통 응답 키: PRD_DE(기간), DT(값), C1_NM/C2_NM(분류), ITM_NM(항목)
    # 통계표에 따라 C1이 시도, C2가 시군구일 수도 있고 한 칸에 같이 있을 수도 있어서
    # 처음 한 번은 unsold_raw.csv 를 열어보고 아래 매핑을 맞춰주세요.
    df = pd.DataFrame({
        "ym": raw["PRD_DE"].astype(str).str[:6],
        "region_1": raw.get("C1_NM", ""),
        "region_2": raw.get("C2_NM", ""),
        "item": raw.get("ITM_NM", ""),
        "unsold": pd.to_numeric(raw["DT"], errors="coerce"),
    })
    df["sido"] = df["region_1"].map(lambda x: SIDO_SHORT.get(x, x))
    df["sigungu"] = df["region_2"].fillna("")
    save(df, config.INTERIM / "unsold.csv")


if __name__ == "__main__":
    main()

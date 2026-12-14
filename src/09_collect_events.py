"""4주차: 부실 이벤트 라벨 (DART 공시 목록 → 제목으로 자동 분류).

1) 건설사별 2015년~오늘 전체 공시 목록 수집 (DART list.json)
2) 공시 제목으로 부실 이벤트 분류
3) 회사별 '첫 부실 시점' 정리 + 신용등급 하락 수기 입력용 빈 양식 생성

실행: python src/09_collect_events.py
결과: data/raw/dart_list/{corp_code}.json   공시 목록 원본 (이어받기)
      data/interim/filings.csv               전체 공시 목록
      data/processed/events.csv              부실 이벤트로 분류된 공시
      data/processed/distress_episodes.csv   회사별 부실 에피소드 (라벨의 기준)
      data/manual/credit_rating_events.csv   신용등급 하락 수기 입력 양식 (없을 때만 생성)
"""
from __future__ import annotations

import json
import re
import time
from datetime import date

import pandas as pd

from common import config, get, require, save

URL = "https://opendart.fss.or.kr/api/list.json"
CACHE = config.RAW / "dart_list"
CACHE.mkdir(exist_ok=True)
MANUAL = config.DATA / "manual"
MANUAL.mkdir(exist_ok=True)

# (분류, 강도, 공시 제목 패턴) — 띄어쓰기 지운 제목에 적용, 위에서부터 먼저 맞는 것
# strong = 그 자체로 부실 (라벨),  medium = 부실 경고 신호 (라벨 아님, 분석용)
# 2026-12 검수 반영: 영업정지(행정처분)는 재무 부실이 아니라 제외
RULES = [
    ("회생절차", "strong", r"회생절차개시(신청|결정)"),
    ("워크아웃", "strong", r"관리절차개시|기업구조개선|공동관리|워크아웃"),
    ("부도", "strong", r"부도발생|당좌거래정지|어음부도"),
    ("감사의견", "strong", r"감사의견(거절|부적정|한정)|의견거절"),
    ("상장폐지사유", "medium", r"내부결산시점|상장폐지사유|형식적상장폐지"),
    ("실질심사", "medium", r"상장적격성실질심사"),   # 횡령·배임 등 지배구조 사유도 섞여 있음
    ("관리종목", "medium", r"관리종목지정"),
    ("자본잠식", "medium", r"자본잠식"),
]
# 오탐 제거
EXCLUDE = "|".join([
    r"해제|취소|철회|종결|종료|미해당|해소|기각|제외",   # 반대 의미
    r"종속회사|자회사|피보증|담보\)?법인",               # 다른 회사 사건
    r"우려|미달|거래실적부진",                          # 가능성 경고·주가 기준
    r"조회공시|풍문",                                  # 소문
    r"기한안내|개선계획",                              # 절차 안내
])
EPISODE_GAP_DAYS = 730   # 강한 사건 사이가 2년 넘으면 별개 에피소드


def fetch_list(corp_code: str) -> list:
    path = CACHE / f"{corp_code}.json"
    if path.exists():
        return json.loads(path.read_text())
    rows, page = [], 1
    while True:
        res = get(URL, {"crtfc_key": config.DART_KEY, "corp_code": corp_code,
                        "bgn_de": "20150101", "end_de": date.today().strftime("%Y%m%d"),
                        "page_no": page, "page_count": 100})
        if res.get("status") == "020":
            raise SystemExit("DART 하루 호출 한도 초과. 내일 다시 실행하면 이어서 받아요.")
        if res.get("status") != "000":   # 013 = 공시 없음
            break
        rows.extend(res["list"])
        if page >= int(res.get("total_page", 1)):
            break
        page += 1
        time.sleep(0.1)
    path.write_text(json.dumps(rows, ensure_ascii=False))
    return rows


def classify(title: str) -> tuple[str, str] | tuple[None, None]:
    t = re.sub(r"\s", "", str(title))
    t = re.sub(r"^\[.*?\]", "", t)          # [기재정정] 같은 머리말 제거
    if re.search(EXCLUDE, t):
        return (None, None)
    for cat, sev, pat in RULES:
        if re.search(pat, t):
            return (cat, sev)
    return (None, None)


def build_episodes(ev: pd.DataFrame) -> pd.DataFrame:
    """강한 사건을 회사별 에피소드로 묶고, 직전 2년 안의 첫 경고 신호를 붙임."""
    out = []
    for (code, name), g in ev.groupby(["corp_code", "corp_name"]):
        strong = g[g["severity"] == "strong"].sort_values("event_date")
        medium = g[g["severity"] == "medium"]
        ep, last = 0, None
        rows = []
        for _, r in strong.iterrows():
            if last is None or (r["event_date"] - last).days > EPISODE_GAP_DAYS:
                ep += 1
                rows.append({"corp_code": code, "corp_name": name, "episode": ep,
                             "start": r["event_date"], "end": r["event_date"], "cats": []})
            rows[-1]["end"] = r["event_date"]
            rows[-1]["cats"].append(r["category"])
            last = r["event_date"]
        for row in rows:
            w = medium[(medium["event_date"] <= row["start"]) &
                       (medium["event_date"] >= row["start"] - pd.Timedelta(days=EPISODE_GAP_DAYS))]
            row["first_warning"] = w["event_date"].min() if len(w) else pd.NaT
            row["lead_days"] = (row["start"] - row["first_warning"]).days if len(w) else None
            row["categories"] = ", ".join(dict.fromkeys(row.pop("cats")))
            out.append(row)
    cols = ["corp_code", "corp_name", "episode", "start", "end", "categories", "first_warning", "lead_days"]
    return pd.DataFrame(out, columns=cols).sort_values("start").reset_index(drop=True)


def main():
    require(config.DART_KEY, "DART_API_KEY")
    uni = pd.read_csv(config.INTERIM / "universe.csv", dtype=str)
    print(f"■ 공시 목록 수집: {len(uni)}개사")
    rows = []
    for i, c in uni.iterrows():
        lst = fetch_list(c["corp_code"])
        print(f"  [{i + 1:>2}/{len(uni)}] {c['corp_name']}: 공시 {len(lst):,}건")
        rows.extend(lst)
    filings = pd.DataFrame(rows)
    save(filings, config.INTERIM / "filings.csv")

    print("■ 부실 이벤트 분류")
    cls = filings["report_nm"].apply(classify)
    filings["category"] = [c[0] for c in cls]
    filings["severity"] = [c[1] for c in cls]
    ev = filings.dropna(subset=["category"]).copy()
    ev["event_date"] = pd.to_datetime(ev["rcept_dt"], format="%Y%m%d")
    ev = ev.sort_values(["corp_code", "event_date"])
    cols = ["corp_code", "corp_name", "stock_code", "event_date", "category", "severity",
            "report_nm", "flr_nm", "rcept_no"]
    ev = ev[cols]
    save(ev, config.PROCESSED / "events.csv")
    print(ev.groupby(["severity", "category"]).agg(공시수=("rcept_no", "size"),
                                                   회사수=("corp_code", "nunique")).to_string())

    episodes = build_episodes(ev)
    save(episodes, config.PROCESSED / "distress_episodes.csv")
    print(f"\n■ 부실 에피소드 {len(episodes)}건 (강한 사건 기준, {EPISODE_GAP_DAYS}일 넘게 떨어지면 별개)")
    print(episodes.to_string(index=False))
    warn_only = sorted(set(ev.loc[ev["severity"] == "medium", "corp_name"]) - set(episodes["corp_name"]))
    print(f"\n  경고 신호만 있고 강한 부실은 없는 회사: {', '.join(warn_only) or '없음'}")

    tmpl = MANUAL / "credit_rating_events.csv"
    if not tmpl.exists():
        pd.DataFrame(columns=["corp_name", "event_date", "agency", "rating_from", "rating_to",
                              "source_url"]).to_csv(tmpl, index=False, encoding="utf-8-sig")
        print(f"\n  신용등급 수기 입력 양식 생성: {tmpl.relative_to(config.ROOT)}")


if __name__ == "__main__":
    main()
"""API 호출·저장 공통 함수."""
from __future__ import annotations
import sys
import time
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402


def get(url: str, params: dict | None = None, retries: int = 3, sleep: float = 1.0,
        as_json: bool = True):
    """GET 요청. 실패하면 간격을 늘려가며 재시도."""
    for attempt in range(1, retries + 1):
        try:
            r = requests.get(url, params=params, timeout=30)
            r.raise_for_status()
            return r.json() if as_json else r.content
        except (requests.RequestException, ValueError) as e:
            if attempt == retries:
                raise
            print(f"  재시도 {attempt}/{retries}: {e}")
            time.sleep(sleep * attempt)


def require(key_value: str, name: str):
    if not key_value:
        sys.exit(f"[중단] .env 에 {name} 가 비어 있어요. .env.example 을 참고해서 채워주세요.")


def save(df: pd.DataFrame, path: Path):
    """CSV 저장 (엑셀에서 한글 안 깨지게 utf-8-sig)."""
    df.to_csv(path, index=False, encoding="utf-8-sig")
    print(f"  저장: {path.relative_to(config.ROOT)}  ({len(df):,}행)")


# ── 지역명 정규화 ───────────────────────────────────
# 출처마다 '서울특별시' / '서울' 처럼 표기가 달라서 짧은 이름으로 통일
SIDO_SHORT = {
    "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
    "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종",
    "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원", "충청북도": "충북",
    "충청남도": "충남", "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남",
    "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주",
}


def split_region(address: str) -> tuple[str, str]:
    """'경기도 화성시 동탄면 ...' → ('경기', '화성시')"""
    if not isinstance(address, str) or not address.strip():
        return ("", "")
    parts = address.split()
    sido = SIDO_SHORT.get(parts[0], parts[0])
    if sido == "세종":
        return (sido, "세종시")
    sigungu = parts[1] if len(parts) > 1 else ""
    # '성남시 분당구' 처럼 구가 있는 시는 '성남시'까지만 (미분양 통계 단위와 맞춤)
    return (sido, sigungu)

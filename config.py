"""프로젝트 공통 설정: 경로, API 키, 응답 필드 이름."""
from pathlib import Path
import os

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# ── 경로 ─────────────────────────────────────────────
DATA = ROOT / "data"
RAW = DATA / "raw"            # API에서 받은 원본 그대로
INTERIM = DATA / "interim"    # 정리·필터링한 중간 결과
PROCESSED = DATA / "processed"  # 모델에 들어갈 최종 테이블
for p in (RAW, INTERIM, PROCESSED):
    p.mkdir(parents=True, exist_ok=True)

# ── API 키 (.env에서 읽음) ───────────────────────────
DART_KEY = os.getenv("DART_API_KEY", "")
DATA_GO_KR_KEY = os.getenv("DATA_GO_KR_KEY", "")   # 공공데이터포털 '디코딩' 키
ECOS_KEY = os.getenv("ECOS_API_KEY", "")
KOSIS_UNSOLD_URL = os.getenv("KOSIS_UNSOLD_URL", "")  # KOSIS에서 생성한 URL 통째로

# ── 분석 기간 ───────────────────────────────────────
START_YEAR = 2018
START_DATE = f"{START_YEAR}0101"

# ── 분석 대상 업종 (KSIC 10차) ──────────────────────
# 41 = 종합 건설업 (411 건물 건설업, 412 토목 건설업)
# 42 = 전문직별 공사업 → 필요하면 추가
TARGET_KSIC_PREFIXES = ("41",)

# 업종코드로 안 잡히지만 넣고 싶은 회사 / 빼고 싶은 회사 (DART corp_code 8자리)
MANUAL_INCLUDE: list[str] = []
MANUAL_EXCLUDE: list[str] = []

# ── 청약홈 응답 필드 이름 ───────────────────────────
# 00_check_apis.py 를 돌려서 실제 키 이름이 다르면 여기만 고치면 됨
APPLYHOME_FIELDS = {
    "house_id": "HOUSE_MANAGE_NO",     # 주택관리번호
    "pblanc_no": "PBLANC_NO",          # 공고번호
    "house_name": "HOUSE_NM",          # 주택명
    "address": "HSSPLY_ADRES",         # 공급위치
    "constructor": "CNSTRCT_ENTRPS_NM",  # 시공사  ← 매칭의 핵심
    "developer": "BSNS_MBY_NM",        # 시행사(사업주체)
    "notice_date": "RCRIT_PBLANC_DE",  # 모집공고일
    "total_supply": "TOT_SUPLY_HSHLDCO",  # 공급규모(세대)
}
COMPETITION_FIELDS = {
    "house_id": "HOUSE_MANAGE_NO",
    "house_type": "HOUSE_TY",          # 주택형 (예: 084.9800A)
    "supply": "SUPLY_HSHLDCO",         # 공급세대수
    "applicants": "REQ_CNT",           # 접수건수
    "rate": "CMPET_RATE",              # 경쟁률
    "rank": "SUBSCRPT_RANK_CODE",      # 순위 (1, 2)
}

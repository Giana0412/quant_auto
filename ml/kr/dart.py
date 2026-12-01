"""DART(OpenDartReader) 래퍼 — API 키 읽기와 안전한 생성.

키: 환경변수 QA_DART_KEY, 없으면 ~/.config/quant_auto/dart_key (QA_DART_KEY_FILE 로 경로 변경) 첫 줄.
🔴 키는 출력·저장·커밋하지 않는다. 발급: README.md 참고(opendart.fss.or.kr, 무료).
OpenDartReader 는 생성할 때 현재 폴더에 docs_cache/ 를 만들고 .env 를 읽는다 → 캐시 폴더로 옮겨서 만든다.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import loader


class DartKeyMissing(RuntimeError):
    pass


def dart_key() -> str:
    k = os.environ.get("QA_DART_KEY", "").strip()
    if k:
        return k
    f = Path(os.environ.get("QA_DART_KEY_FILE", Path.home() / ".config" / "quant_auto" / "dart_key")).expanduser()
    if f.is_file():
        lines = f.read_text().splitlines()
        if lines and lines[0].strip():
            return lines[0].strip()
    raise DartKeyMissing(
        "DART API 키가 없다. opendart.fss.or.kr 에서 무료 인증키를 신청(회원가입 → 인증키 신청/관리)한 뒤, "
        "환경변수 QA_DART_KEY 를 두거나 ~/.config/quant_auto/dart_key (QA_DART_KEY_FILE 로 경로 변경) 첫 줄에 "
        "키만 적고 chmod 600 하라. 키는 커밋·출력 금지.")


def reader():
    """OpenDartReader 인스턴스. 키가 없으면 DartKeyMissing."""
    key = dart_key()
    from opendartreader import OpenDartReader
    d = loader.RUNS / "dart"
    d.mkdir(parents=True, exist_ok=True)
    cwd = os.getcwd()
    os.chdir(d)  # docs_cache/ 가 여기 생긴다
    try:
        return OpenDartReader(key)
    finally:
        os.chdir(cwd)


def filings(corp: str, start: str, end: str, kind: str = "A"):
    """공시 목록(기본 정기공시). corp = 종목코드. 접수일(rcept_dt)이 공시 시점이다 — 재무는 그 날짜 이후에만 쓴다."""
    return reader().list(corp, start=start, end=end, kind=kind)


def financials(corp: str, year: int, reprt_code: str = "11011"):
    """사업보고서(11011) 등 재무제표. 🔴 사업연도 말이 아니라 공시 접수일 이후부터 사용 가능(look-ahead 주의)."""
    return reader().finstate(corp, year, reprt_code=reprt_code)

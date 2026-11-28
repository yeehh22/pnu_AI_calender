import json
import os
import time
from datetime import datetime
from typing import List, Literal, Optional

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field

from schedule_utils import KST

WEEKDAYS_KR = ["월", "화", "수", "목", "금", "토", "일"]

# (모델 ID, 해당 모델에서 지원하는 가장 빠른 thinking_level)
MODEL_CANDIDATES = [
    ("gemini-3.5-flash-lite", types.ThinkingLevel.MINIMAL),
    ("gemini-3.1-flash-lite", types.ThinkingLevel.MINIMAL),
    ("gemini-3.6-flash", types.ThinkingLevel.LOW),
    ("gemini-3.8-flash", types.ThinkingLevel.LOW),
]


class ExtractedSchedule(BaseModel):
    title: str = Field(description="일정 제목 (간결하고 명확하게)")
    date: Optional[str] = Field(
        default=None,
        description="일정 날짜 (YYYY-MM-DD). 원문에 명확하지 않으면 추측하지 말고 null",
    )
    time: Optional[str] = Field(
        default=None,
        description="일정 시간 (24시간제 HH:MM, 예: 19:00). 명확하지 않으면 추측하지 말고 null",
    )
    category: Literal["시험", "과제", "발표", "행사", "기타"] = Field(
        default="기타",
        description="일정 종류: 시험, 과제, 발표, 행사, 기타 중 하나",
    )
    is_deadline: bool = Field(default=False, description="'~까지 제출' 같은 마감일 성격이면 true")
    location: Optional[str] = Field(default=None, description="장소(강의실 등). 없으면 null")
    notes: Optional[str] = Field(default=None, description="준비물, 범위, 제출 방식 등 기타 정보")


class ExtractionResult(BaseModel):
    events: List[ExtractedSchedule] = Field(description="추출된 일정 목록")


def _get_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key
    try:
        import streamlit as st
        return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        return ""


def extract_schedules(
    text_input: str = "",
    file_bytes: Optional[bytes] = None,
    file_name: Optional[str] = None,
    mime_type: Optional[str] = None,
) -> List[dict]:
    key = _get_api_key()
    if not key:
        raise ValueError("GEMINI_API_KEY가 설정되지 않았습니다. Streamlit Secrets 설정을 확인하세요.")

    client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=25_000))
    now_kst = datetime.now(KST)
    today_str = now_kst.strftime("%Y-%m-%d")

    system_prompt = f"""
    당신은 대학생의 시험·과제·일정을 정확히 정리하는 AI 비서입니다.
    오늘 날짜는 {today_str} ({WEEKDAYS_KR[now_kst.weekday()]}요일)입니다.

    [추출 규칙]
    1. 인사말·잡담·홍보 문구를 제거하고 캘린더에 등록할 일정만 추출하세요. 여러 개면 모두 리스트로 추출합니다.
    2. '내일', '다음 주 월요일', '12월 15일' 같은 표현은 {today_str} 기준으로 지나지 않은 가장 가까운 미래 날짜(YYYY-MM-DD)로 계산하세요.
    3. [매우 중요] 날짜나 시간 정보가 명확히 없으면 절대로 추측하지 말고 반드시 null로 두세요.
    4. 일정 종류는 '시험', '과제', '발표', '행사', '기타' 중 하나로 분류하고, '~까지' 형태면 is_deadline=true로 표시하세요.
    """

    contents = [system_prompt]
    if text_input and text_input.strip():
        contents.append(f"[사용자 텍스트 입력]\n{text_input.strip()}")

    if file_bytes and mime_type:
        if mime_type.startswith("text/") or (file_name and file_name.lower().endswith((".txt", ".csv"))):
            try:
                decoded = file_bytes.decode("utf-8")
            except UnicodeDecodeError:
                decoded = file_bytes.decode("cp949", errors="ignore")
            contents.append(f"[업로드된 문서: {file_name}]\n{decoded}")
        else:
            contents.append(types.Part.from_bytes(data=file_bytes, mime_type=mime_type))

    error_logs = []
    for model_name, think_level in MODEL_CANDIDATES:
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=ExtractionResult,
                        thinking_config=types.ThinkingConfig(thinking_level=think_level),
                    ),
                )
                return json.loads(response.text).get("events", [])
            except (httpx.TimeoutException, TimeoutError):
                error_logs.append(f"{model_name}: 응답 시간 초과(25초)")
                break
            except errors.APIError as e:
                code = getattr(e, "code", None)
                msg = getattr(e, "message", str(e))
                error_logs.append(f"{model_name}: HTTP {code} ({msg[:60]})")
                if code == 503 and attempt == 0:
                    time.sleep(1.5)
                    continue
                if code in (503, 404, 429):
                    break
                raise RuntimeError(f"[{model_name}] API 오류 (HTTP {code}): {msg}") from e

    raise RuntimeError(f"모든 AI 모델 호출에 실패했습니다. (상세 원인: {' | '.join(error_logs)})")

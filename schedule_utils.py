import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

KST = timezone(timedelta(hours=9))

CATEGORY_META: Dict[str, Dict[str, str]] = {
    "시험": {"icon": "📚", "dot": "🔴", "bg": "#FEE2E2", "text": "#B91C1C"},
    "과제": {"icon": "📝", "dot": "🔵", "bg": "#DBEAFE", "text": "#1D4ED8"},
    "발표": {"icon": "🎤", "dot": "🟣", "bg": "#F3E8FF", "text": "#7E22CE"},
    "행사": {"icon": "🎉", "dot": "🟢", "bg": "#DCFCE7", "text": "#15803D"},
    "기타": {"icon": "📌", "dot": "⚫", "bg": "#F3F4F6", "text": "#374151"},
}


def get_kst_today() -> date:
    return datetime.now(KST).date()


def with_ids(events: List[dict]) -> List[dict]:
    result = []
    for ev in events:
        item = dict(ev)
        item.setdefault("id", str(uuid.uuid4())[:8])
        result.append(item)
    return result


def calculate_dday(date_str: Optional[str]) -> Tuple[Optional[int], str]:
    if not date_str:
        return None, "날짜 미정"
    try:
        target = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return None, "형식 오류"
    diff = (target - get_kst_today()).days
    if diff == 0:
        return 0, "D-Day"
    return diff, (f"D-{diff}" if diff > 0 else f"D+{abs(diff)}")


def format_time_kr(time_str: Optional[str]) -> str:
    if not time_str:
        return "미정"
    try:
        t = datetime.strptime(time_str.strip(), "%H:%M")
        return f"{'오전' if t.hour < 12 else '오후'} {t.hour % 12 or 12}:{t.minute:02d}"
    except ValueError:
        return time_str


def format_date_kr(date_str: Optional[str]) -> str:
    if not date_str:
        return "날짜 미정"
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
        return f"{d.month}월 {d.day}일"
    except ValueError:
        return date_str


def sort_upcoming_events(events: List[dict]) -> List[dict]:
    upcoming, past = [], []
    for ev in events:
        diff, _ = calculate_dday(ev.get("date"))
        if diff is None:
            continue
        if diff >= 0:
            upcoming.append((diff, ev.get("time") or "23:59", ev))
        else:
            past.append((abs(diff), ev))
    upcoming.sort(key=lambda x: (x[0], x[1]))
    past.sort(key=lambda x: x[0])
    return [x[2] for x in upcoming] + [x[1] for x in past]

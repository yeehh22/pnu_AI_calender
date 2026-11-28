import calendar
import html
import json
from datetime import datetime

import streamlit as st
from streamlit_local_storage import LocalStorage

from ai_extractor import extract_schedules
from schedule_utils import (
    CATEGORY_META,
    calculate_dday,
    format_date_kr,
    format_time_kr,
    get_kst_today,
    sort_upcoming_events,
    with_ids,
)

LS_KEY = "ai_calendar_user_data_v1"
CATEGORIES = ["시험", "과제", "발표", "행사", "기타"]

st.set_page_config(page_title="일정관리 AI", page_icon="📅", layout="wide")

st.markdown(
    """
    <style>
    /* 다크모드/라이트모드 전환을 포함한 상단 설정 메뉴 완전 숨김 */
    #MainMenu, [data-testid="stToolbar"], [data-testid="stDecoration"] {
        display: none !important;
    }
    .main-title { text-align:center; font-size:2.3rem; font-weight:800; color:#111827; margin-bottom:0.3rem; letter-spacing:-0.5px; }
    .sub-title { text-align:center; font-size:1rem; color:#6B7280; margin-bottom:1.8rem; }
    .upload-hint-box { border:2px dashed #CBD5E1; border-radius:14px; padding:24px 16px; text-align:center; background:#F8FAFC; margin-bottom:12px; }
    .upload-plus { font-size:2.4rem; font-weight:300; color:#2563EB; line-height:1; margin-bottom:6px; }
    .card-box { border:1px solid #E5E7EB; border-radius:14px; padding:16px 18px; background:#FFFFFF; box-shadow:0 2px 8px rgba(15,23,42,0.04); margin-bottom:12px; }
    .dday-row { display:flex; justify-content:space-between; align-items:center; padding:10px 12px; border-radius:10px; border:1px solid #E5E7EB; margin-bottom:8px; background:#FFFFFF; }
    .dday-urgent { border-left:5px solid #EF4444; background:#FEF2F2; }
    .dday-soon { border-left:5px solid #F59E0B; background:#FFFBEB; }
    .dday-normal { border-left:5px solid #3B82F6; background:#F8FAFC; }
    .badge { display:inline-block; padding:2px 9px; border-radius:999px; font-size:0.78rem; font-weight:700; }
    div[data-testid="stButton"] button { border-radius:10px; font-weight:600; }
    .cal-weekday { text-align:center; font-weight:700; font-size:0.9rem; padding:6px 0; border-bottom:2px solid #F1F5F9; margin-bottom:6px; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------
# 세션 상태 초기화 및 브라우저 localStorage 연동
# ---------------------------------------------------------
today = get_kst_today()
for key, default in {
    "page": "input",
    "user_name": "",
    "schedules": [],
    "pending_events": [],
    "edit_mode": {},
    "cal_year": today.year,
    "cal_month": today.month,
    "selected_date": today.strftime("%Y-%m-%d"),
    "ls_loaded": False,
    "ls_dirty": False,
    "ls_version": 0,
}.items():
    st.session_state.setdefault(key, default)

localS = LocalStorage(key="ai_cal_local_storage")


def mark_dirty():
    st.session_state.ls_loaded = True
    st.session_state.ls_dirty = True
    st.session_state.ls_version += 1


def load_from_local_storage():
    if st.session_state.ls_loaded:
        return
    try:
        raw = localS.getItem(LS_KEY)
        if not raw:
            return
        parsed = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(parsed, dict):
            st.session_state.schedules = parsed.get("schedules", [])
            st.session_state.user_name = parsed.get("user_name", "")
            st.session_state.ls_loaded = True
    except Exception:
        pass


def sync_to_local_storage():
    if not st.session_state.ls_dirty:
        return
    try:
        payload = json.dumps(
            {"user_name": st.session_state.user_name, "schedules": st.session_state.schedules},
            ensure_ascii=False,
        )
        localS.setItem(LS_KEY, payload, key=f"ls_save_{st.session_state.ls_version}")
        st.session_state.ls_dirty = False
    except Exception:
        pass


def shift_month(delta: int):
    total = st.session_state.cal_year * 12 + (st.session_state.cal_month - 1) + delta
    st.session_state.cal_year, st.session_state.cal_month = divmod(total, 12)
    st.session_state.cal_month += 1


def render_upload_area(title: str, subtitle: str, types_allowed: list, label: str):
    st.markdown(
        f"""
        <div class="upload-hint-box">
            <div class="upload-plus">＋</div>
            <div style="font-weight:600; color:#334155;">{title}</div>
            <div style="font-size:0.82rem; color:#64748B;">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    return st.file_uploader(label, type=types_allowed, label_visibility="collapsed")


load_from_local_storage()


# ---------------------------------------------------------
# 화면 1: 일정 입력 및 AI 분석 결과 확인·수정
# ---------------------------------------------------------
def render_input_page():
    st.markdown('<div class="main-title">📅 일정관리 AI</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-title">파일·사진·텍스트를 입력하면 AI가 날짜, 시간, 종류를 자동 분석해 내 캘린더에 등록합니다.</div>',
        unsafe_allow_html=True,
    )
    st.divider()

    _, center_col, _ = st.columns([0.8, 3.4, 0.8])
    with center_col:
        st.subheader("일정을 입력하세요")
        left_opt, right_input = st.columns([1, 2.3], gap="large")

        with left_opt:
            input_mode = st.radio(
                "입력 방식 선택",
                options=["파일", "사진", "텍스트"],
                index=2,
                help="일정이 적힌 PDF/문서, 스크린샷 사진, 또는 자연어 문장 중 선택하세요.",
            )

        text_input, uploaded_file = "", None
        with right_input:
            if input_mode == "텍스트":
                text_input = st.text_area(
                    "자연어로 일정 입력",
                    height=170,
                    placeholder="예시:\n12월 15일 오후 7시에 생명과학 시험\n11월 30일까지 화학 레포트 제출",
                )
            elif input_mode == "사진":
                uploaded_file = render_upload_area(
                    "시험·과제 일정이 담긴 사진을 추가하세요",
                    "PNG, JPG, JPEG, WEBP 지원",
                    ["png", "jpg", "jpeg", "webp"],
                    "사진 업로드",
                )
                if uploaded_file:
                    st.image(uploaded_file, caption="업로드된 일정 사진", width=280)
            else:
                uploaded_file = render_upload_area(
                    "강의계획서·과제 안내 파일을 추가하세요",
                    "PDF, TXT, CSV 지원",
                    ["pdf", "txt", "csv"],
                    "파일 업로드",
                )

        st.write("")
        new_name = st.text_input(
            "사용자 이름",
            value=st.session_state.user_name,
            placeholder="이름을 입력하세요 (예: 홍길동)",
        )
        if new_name != st.session_state.user_name:
            st.session_state.user_name = new_name
            mark_dirty()

        btn_col1, btn_col2 = st.columns([2, 1])
        with btn_col1:
            analyze_clicked = st.button("✨ 일정 등록하기 (AI 분석)", type="primary", use_container_width=True)
        with btn_col2:
            if st.button("📅 캘린더로 이동", use_container_width=True):
                st.session_state.page = "calendar"
                st.rerun()

        if analyze_clicked:
            if input_mode == "텍스트" and not text_input.strip():
                st.warning("분석할 일정 내용을 입력해 주세요.")
            elif input_mode in ("파일", "사진") and uploaded_file is None:
                st.warning(f"업로드할 {input_mode}을(를) 먼저 선택해 주세요.")
            else:
                with st.spinner("🤖 AI가 일정의 날짜, 시간, 종류를 분석하고 있습니다..."):
                    try:
                        extracted = extract_schedules(
                            text_input=text_input,
                            file_bytes=uploaded_file.getvalue() if uploaded_file else None,
                            file_name=uploaded_file.name if uploaded_file else None,
                            mime_type=uploaded_file.type if uploaded_file else None,
                        )
                        if not extracted:
                            st.info("입력 내용에서 등록할 일정을 찾지 못했습니다. 내용을 조금 더 구체적으로 입력해 보세요.")
                        else:
                            st.session_state.pending_events = extracted
                            st.session_state.edit_mode = {
                                i: (not ev.get("date") or not ev.get("time"))
                                for i, ev in enumerate(extracted)
                            }
                            st.rerun()
                    except Exception as e:
                        st.error(f"AI 분석 중 오류가 발생했습니다: {e}")

        if st.session_state.pending_events:
            st.divider()
            st.subheader("🔍 AI 분석 결과 확인")
            st.caption("등록 전 내용을 확인해 주세요. 날짜나 시간이 비어 있는 경우 직접 수정할 수 있습니다.")

            for idx, ev in enumerate(st.session_state.pending_events):
                cat = ev.get("category", "기타")
                icon = CATEGORY_META.get(cat, CATEGORY_META["기타"])["icon"]
                missing = [label for label, field in (("날짜", "date"), ("시간", "time")) if not ev.get(field)]

                with st.container(border=True):
                    if missing:
                        st.warning(f"⚠️ AI가 자료에서 **{'·'.join(missing)}** 정보를 명확히 찾지 못했습니다. 확인 후 입력해 주세요.")

                    if st.session_state.edit_mode.get(idx, False):
                        new_title = st.text_input("일정 제목", value=ev.get("title", ""), key=f"ed_title_{idx}")
                        c1, c2, c3 = st.columns(3)
                        with c1:
                            try:
                                default_d = datetime.strptime(ev["date"], "%Y-%m-%d").date() if ev.get("date") else today
                            except ValueError:
                                default_d = today
                            picked_date = st.date_input("날짜 (필수)", value=default_d, key=f"ed_date_{idx}")
                        with c2:
                            new_time = st.text_input("시간 (HH:MM, 미정이면 비움)", value=ev.get("time") or "", placeholder="예: 19:00", key=f"ed_time_{idx}")
                        with c3:
                            new_cat = st.selectbox("일정 종류", CATEGORIES, index=CATEGORIES.index(cat) if cat in CATEGORIES else 4, key=f"ed_cat_{idx}")

                        c4, c5 = st.columns(2)
                        with c4:
                            new_loc = st.text_input("장소", value=ev.get("location") or "", placeholder="미정", key=f"ed_loc_{idx}")
                        with c5:
                            new_notes = st.text_input("기타 정보", value=ev.get("notes") or "", placeholder="메모·범위 등", key=f"ed_notes_{idx}")

                        sc1, sc2 = st.columns(2)
                        with sc1:
                            if st.button("✅ 수정 완료", key=f"save_ed_{idx}", use_container_width=True):
                                st.session_state.pending_events[idx].update({
                                    "title": new_title.strip() or "제목 없는 일정",
                                    "date": picked_date.strftime("%Y-%m-%d"),
                                    "time": new_time.strip() or None,
                                    "category": new_cat,
                                    "location": new_loc.strip() or None,
                                    "notes": new_notes.strip() or None,
                                })
                                st.session_state.edit_mode[idx] = False
                                st.rerun()
                        with sc2:
                            if st.button("🗑 이 일정 제외", key=f"del_ed_{idx}", use_container_width=True):
                                st.session_state.pending_events.pop(idx)
                                st.rerun()
                    else:
                        st.markdown(f"#### {icon} {ev.get('title', '제목 없음')}")
                        st.markdown(
                            f"- 📅 **날짜:** {format_date_kr(ev.get('date'))} (`{ev.get('date') or '미정'}`)\n"
                            f"- ⏰ **시간:** {format_time_kr(ev.get('time'))}\n"
                            f"- 🏷 **일정 종류:** {cat}\n"
                            f"- 📍 **장소:** {ev.get('location') or '미정'}"
                        )
                        if ev.get("notes"):
                            st.caption(f"💬 메모: {ev['notes']}")

                        ac1, ac2 = st.columns(2)
                        with ac1:
                            if st.button("✏️ 수정", key=f"open_ed_{idx}", use_container_width=True):
                                st.session_state.edit_mode[idx] = True
                                st.rerun()
                        with ac2:
                            if st.button("🗑 제외", key=f"drop_ev_{idx}", use_container_width=True):
                                st.session_state.pending_events.pop(idx)
                                st.rerun()

            st.write("")
            reg_col1, reg_col2 = st.columns([2, 1])
            with reg_col1:
                if st.button("📌 캘린더에 등록", type="primary", use_container_width=True):
                    if any(not e.get("date") for e in st.session_state.pending_events):
                        st.error("날짜가 비어 있는 일정이 있습니다. [수정 완료] 버튼을 눌러 날짜를 확정해 주세요.")
                    else:
                        st.session_state.schedules.extend(with_ids(st.session_state.pending_events))
                        first_date = st.session_state.pending_events[0]["date"]
                        dt = datetime.strptime(first_date, "%Y-%m-%d").date()
                        st.session_state.cal_year, st.session_state.cal_month = dt.year, dt.month
                        st.session_state.selected_date = first_date
                        st.session_state.pending_events = []
                        st.session_state.edit_mode = {}
                        st.session_state.page = "calendar"
                        mark_dirty()
                        st.rerun()
            with reg_col2:
                if st.button("취소", use_container_width=True):
                    st.session_state.pending_events = []
                    st.session_state.edit_mode = {}
                    st.rerun()


# ---------------------------------------------------------
# 화면 2: 월간 캘린더 + D-day 목록 + 일정 상세 카드
# ---------------------------------------------------------
def render_calendar_page():
    top_left, top_center, top_right = st.columns([1.2, 2.6, 1.2])
    with top_left:
        if st.button("← 일정 추가하기", use_container_width=True):
            st.session_state.page = "input"
            st.rerun()

    with top_center:
        nav_prev, nav_title, nav_next = st.columns([1, 2.2, 1])
        with nav_prev:
            if st.button("◀ 이전 달", use_container_width=True):
                shift_month(-1)
                st.rerun()
        with nav_title:
            st.markdown(
                f"<h2 style='text-align:center; margin:0; padding-top:2px;'>{st.session_state.cal_year}년 {st.session_state.cal_month}월</h2>",
                unsafe_allow_html=True,
            )
        with nav_next:
            if st.button("다음 달 ▶", use_container_width=True):
                shift_month(1)
                st.rerun()

    with top_right:
        owner = f"{html.escape(st.session_state.user_name)}님의 캘린더" if st.session_state.user_name else "일정관리 AI"
        st.markdown(
            f"<div style='text-align:right; padding-top:8px; font-weight:700; color:#374151;'>👤 {owner}</div>",
            unsafe_allow_html=True,
        )

    st.divider()

    col_dday, col_cal, col_detail = st.columns([1.15, 2.35, 1.35], gap="large")
    all_events = st.session_state.schedules

    # [왼쪽] D-day 목록
    with col_dday:
        st.markdown("### ⏳ D-day 목록")
        sorted_events = sort_upcoming_events(all_events)
        if not sorted_events:
            st.info("등록된 일정이 없습니다.\n상단 [← 일정 추가하기]에서 일정을 등록해 보세요.")
        else:
            for ev in sorted_events[:12]:
                diff, dday_label = calculate_dday(ev.get("date"))
                icon = CATEGORY_META.get(ev.get("category", "기타"), CATEGORY_META["기타"])["icon"]
                if diff is not None and 0 <= diff <= 3:
                    row_cls, badge_style = "dday-urgent", "background:#EF4444; color:#FFFFFF;"
                elif diff is not None and 4 <= diff <= 7:
                    row_cls, badge_style = "dday-soon", "background:#F59E0B; color:#FFFFFF;"
                elif diff is not None and diff > 7:
                    row_cls, badge_style = "dday-normal", "background:#DBEAFE; color:#1D4ED8;"
                else:
                    row_cls, badge_style = "", "background:#E5E7EB; color:#6B7280;"

                st.markdown(
                    f"""
                    <div class="dday-row {row_cls}">
                        <div style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:68%;">
                            <span style="font-weight:700; font-size:0.92rem;">{icon} {html.escape(ev.get('title', ''))}</span><br/>
                            <span style="font-size:0.75rem; color:#6B7280;">{format_date_kr(ev.get('date'))}</span>
                        </div>
                        <span class="badge" style="{badge_style}">{dday_label}</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    # [중앙] 대형 월간 캘린더
    with col_cal:
        events_by_date = {}
        for ev in all_events:
            if ev.get("date"):
                events_by_date.setdefault(ev["date"], []).append(ev)

        weekdays = ["일", "월", "화", "수", "목", "금", "토"]
        for i, (col, day_name) in enumerate(zip(st.columns(7), weekdays)):
            color = "#DC2626" if i == 0 else ("#2563EB" if i == 6 else "#374151")
            col.markdown(f"<div class='cal-weekday' style='color:{color};'>{day_name}</div>", unsafe_allow_html=True)

        today_str = today.strftime("%Y-%m-%d")
        for week in calendar.Calendar(firstweekday=6).monthdayscalendar(st.session_state.cal_year, st.session_state.cal_month):
            for col, day_num in zip(st.columns(7), week):
                with col:
                    if day_num == 0:
                        st.markdown("<div style='height:54px;'></div>", unsafe_allow_html=True)
                        continue
                    date_str = f"{st.session_state.cal_year:04d}-{st.session_state.cal_month:02d}-{day_num:02d}"
                    day_events = events_by_date.get(date_str, [])
                    dots = "".join(CATEGORY_META.get(e.get("category", "기타"), CATEGORY_META["기타"])["dot"] for e in day_events[:3])
                    if len(day_events) > 3:
                        dots += "+"

                    day_label = f"{day_num}•" if date_str == today_str else f"{day_num}"
                    btn_label = f"{day_label}\n{dots or '\u00a0'}"
                    if st.button(
                        btn_label,
                        key=f"day_btn_{date_str}",
                        type="primary" if date_str == st.session_state.selected_date else "secondary",
                        use_container_width=True,
                    ):
                        st.session_state.selected_date = date_str
                        st.rerun()

        st.caption("🔴 시험   🔵 과제   🟣 발표   🟢 행사   ⚫ 기타   |   날짜 뒤 • 표시: 오늘")

    # [오른쪽] 선택 날짜 상세 카드
    with col_detail:
        sel_date = st.session_state.selected_date
        st.markdown(f"### 📌 {format_date_kr(sel_date)}")

        day_items = sorted(
            [ev for ev in all_events if ev.get("date") == sel_date],
            key=lambda x: x.get("time") or "23:59",
        )
        if not day_items:
            st.markdown(
                '<div class="card-box" style="text-align:center; color:#6B7280; padding:32px 16px;">선택한 날짜에 등록된 일정이 없습니다.</div>',
                unsafe_allow_html=True,
            )
        else:
            for ev in day_items:
                cat = ev.get("category", "기타")
                meta = CATEGORY_META.get(cat, CATEGORY_META["기타"])
                _, dday_label = calculate_dday(ev.get("date"))
                cat_text = f"{cat} (마감일)" if ev.get("is_deadline") else cat
                notes_html = (
                    f"<div style='margin-top:8px; padding-top:8px; border-top:1px dashed #E5E7EB; font-size:0.84rem; color:#4B5563;'>💬 {html.escape(ev['notes'])}</div>"
                    if ev.get("notes")
                    else ""
                )

                st.markdown(
                    f"""
                    <div class="card-box">
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
                            <span class="badge" style="background:{meta['bg']}; color:{meta['text']};">{meta['icon']} {cat}</span>
                            <span style="font-weight:800; color:#EF4444; font-size:0.88rem;">{dday_label}</span>
                        </div>
                        <div style="font-size:1.05rem; font-weight:700; color:#111827; margin-bottom:10px;">
                            {html.escape(ev.get('title', ''))}
                        </div>
                        <div style="font-size:0.9rem; color:#374151; line-height:1.7;">
                            • <b>일정 종류:</b> {cat_text}<br/>
                            • <b>시간:</b> {format_time_kr(ev.get('time'))}<br/>
                            • <b>D-day:</b> {dday_label}<br/>
                            • <b>장소:</b> {html.escape(ev.get('location') or '미정')}
                        </div>
                        {notes_html}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                if st.button("🗑 일정 삭제", key=f"del_{ev.get('id')}", use_container_width=True):
                    st.session_state.schedules = [x for x in st.session_state.schedules if x.get("id") != ev.get("id")]
                    mark_dirty()
                    st.rerun()


if st.session_state.page == "input":
    render_input_page()
else:
    render_calendar_page()

sync_to_local_storage()

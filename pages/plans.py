import calendar
import re
from datetime import date as _date, timedelta

import dash
import dash_bootstrap_components as dbc
from dash import ALL, Input, Output, State, callback, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store
from data.schema import DOC_CATEGORIES, PLAN_CATEGORIES

dash.register_page(__name__, path="/plans", title="일정·자료", name="일정·자료")

WEEK = ["일", "월", "화", "수", "목", "금", "토"]
CAT_COLOR = {"예배": "primary", "행사": "success", "수련회": "danger", "교육": "info", "봉사": "warning", "기타": "secondary"}


def _owner(name):
    return html.Div(f"등록자: {name or '기록 없음'}", className="small-muted")


def _add_title(u):
    return html.Div([html.Div("일정 추가", className="fw-bold"), _owner(u["name"])], className="mb-2 pt-3 border-top")


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "docs"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("일정·자료실", ui.no_dept())
    y = int(auth.current_year())
    years = sorted({p.get("year") for p in store.find("plans", dept_id=dept)} |
                   {d.get("year") for d in store.find("documents", dept_id=dept)} | {str(y), str(y + 1)}, reverse=True)
    plan_form = html.Div([
        dcc.Store(id="pl-edit", data=""),  # 수정 중인 일정 id (비어 있으면 새 일정)
        html.Div(_add_title(u), id="pl-form-title"),
        dbc.Row([ui.field("시작일", dbc.Input(id="pl-date", type="date"), md=6, width=6),
                 ui.field("종료일 (하루면 비움)", dbc.Input(id="pl-end", type="date"), md=6, width=6),
                 ui.field("시작 시간 (종일이면 비움)", dbc.Input(id="pl-time", type="time"), md=6, width=6),
                 ui.field("끝나는 시간 (선택)", dbc.Input(id="pl-etime", type="time"), md=6, width=6),
                 ui.field("제목", dbc.Input(id="pl-title"), md=8, width=8),
                 ui.field("구분", dbc.Select(id="pl-cat", options=ui.list_opts(PLAN_CATEGORIES), value="행사"), md=4, width=4),
                 ui.field("내용·담당", dbc.Input(id="pl-desc"), md=12)]),
        html.Div(id="pl-form-msg"),
        dbc.Button("추가", id="pl-add", size="sm", color="primary"),
    ], style=None if auth.has(u, "plans_edit") else {"display": "none"})
    modal = dbc.Modal([dbc.ModalHeader(dbc.ModalTitle(id="pl-modal-title")),
                       dbc.ModalBody([html.Div(id="pl-day-list"), plan_form])],
                      id="pl-modal", is_open=False)
    t = sv.today() if sv.today().year == y else sv.parse_date(sv.default_date(y))
    cal = dbc.Card(dbc.CardBody([
        dcc.Store(id="pl-month", data=f"{t.year}-{t.month:02d}"),
        html.Div([dbc.Button(html.I(className="bi bi-chevron-left"), id="pl-prev", color="light", size="sm"),
                  html.Span(id="pl-month-label", className="fw-bold fs-5"),
                  dbc.Button(html.I(className="bi bi-chevron-right"), id="pl-next", color="light", size="sm")],
                 className="d-flex justify-content-between align-items-center mb-2"),
        html.Div(id="pl-cal"),
        html.Div("날짜를 누르면 그날 일정을 보고" + (" 새 일정을 등록할 수 있습니다." if auth.has(u, "plans_edit") else "니다."),
                 className="small text-muted mt-2"),
    ]), className="mb-3 shadow-sm")
    doc_form = dbc.Card(dbc.CardBody([
        html.Div("자료 올리기", className="fw-bold mb-2"),
        dbc.Row([ui.field("제목", dbc.Input(id="dc-title"), md=5, width=12),
                 ui.field("분류", dbc.Select(id="dc-cat", options=ui.list_opts(DOC_CATEGORIES), value="기타"), md=3, width=6),
                 ui.field("연도", dbc.Input(id="dc-year", value=str(y)), md=2, width=6),
                 ui.field("메모", dbc.Input(id="dc-note"), md=12)]),
        dbc.Checkbox(id="dc-share", label="임원·예배팀원 계정에 공유", value=False, className="mb-2"),
        ui.upload("dc-file", "파일 선택 (PDF·한글·엑셀·사진 등)"), html.Div(id="dc-fname", className="small text-muted mt-1"),
        dbc.Button("올리기", id="dc-add", size="sm", color="primary", className="mt-2"),
    ]), className="mb-3 bg-light") if auth.has(u, "docs_upload") else None
    return ui.page("일정·자료실", html.Div(id="pl-msg"),
                   dbc.Select(id="pl-year", options=ui.list_opts(years), value=str(y), className="mb-3", style={"maxWidth": "140px"}),
                   modal,
                   dbc.Tabs([dbc.Tab(html.Div(cal, className="pt-3"), label="달력", tab_id="cal"),
                             dbc.Tab(html.Div([html.Div(id="pl-list")], className="pt-3"), label="연간 계획", tab_id="year"),
                             dbc.Tab(html.Div([html.Div(id="dc-list"), doc_form], className="pt-3"), label="자료실", tab_id="docs")],
                            active_tab="cal"))  # 정해 두지 않으면 메뉴로 들어왔을 때 아무 탭도 안 열림


def _edit_button(p, at):
    return dbc.Button("수정", id={"type": "pl-ed", "id": p["id"], "at": at}, size="sm", color="link", className="p-0 me-2")


@callback(Output("pl-list", "children"), Output("dc-list", "children"), Input("pl-year", "value"), Input("pl-msg", "children"))
def render(year, _):
    u = auth.current_user()
    if not auth.has(u, "docs"):
        raise PreventUpdate
    dept = auth.current_dept_id(u)
    plans = sorted([p for p in store.find("plans", dept_id=dept) if p.get("year") == year], key=sv.plan_key)
    t = sv.today().isoformat()
    prow = []
    for p in plans:
        prow.append([html.Span(sv.plan_when(p), className="text-muted" if (p.get("end_date") or p["date"]) < t else "fw-bold"),
                     ui.badge(p.get("category", ""), "light", "text-dark"), p["title"], p.get("description", ""),
                     html.Span(p.get("owner") or "-", className="small-muted text-nowrap"),
                     html.Div([_edit_button(p, "list"),
                               dbc.Button("삭제", id={"type": "pl-del", "id": p["id"]}, size="sm", color="link",
                                          className="text-danger p-0")], className="text-nowrap") if auth.can_edit_plan(u, p) else ""])
    plan_view = ui.table(["날짜", "구분", "제목", "내용", html.Span("등록자", className="text-nowrap"), ""], prow) if prow else dbc.Alert("등록된 일정이 없습니다.", color="light")
    docs = [d for d in store.find("documents", dept_id=dept) if d.get("year") == year]
    if auth.is_member_role(u):
        docs = [d for d in docs if d.get("share_officer") == "Y"]
    docs.sort(key=lambda d: d.get("created_at", ""), reverse=True)
    drow = []
    for d in docs:
        mine = auth.is_full(u) or d.get("uploaded_by") == u["name"]
        drow.append([ui.badge(d.get("category", ""), "light", "text-dark"),
                     html.A([html.I(className="bi bi-paperclip me-1"), d["title"] or d.get("file_name")],
                            href=f"/file/{d['file_id']}", target="_blank"),
                     ui.badge("임원공유", "info") if d.get("share_officer") == "Y" else "",
                     html.Span(f"{d.get('uploaded_by', '')} · {d.get('created_at', '')[:10]}", className="small-muted"),
                     dbc.Button("삭제", id={"type": "dc-del", "id": d["id"]}, size="sm", color="link", className="text-danger p-0")
                     if mine and auth.has(u, "docs_upload") else ""])
    doc_view = ui.table(["분류", "자료", "", "올린 사람", ""], drow) if drow else dbc.Alert("자료가 없습니다.", color="light")
    return plan_view, doc_view


@callback(Output("pl-msg", "children"), Output("pl-form-msg", "children"), Input("pl-add", "n_clicks"),
          State("pl-date", "value"), State("pl-end", "value"),
          State("pl-title", "value"), State("pl-cat", "value"), State("pl-desc", "value"),
          State("pl-time", "value"), State("pl-etime", "value"), State("pl-edit", "data"), prevent_initial_call=True)
def save_plan(n, d, end, title, cat, desc, t1, t2, pid):
    """새 일정 추가, pid 가 있으면 그 일정 수정"""
    u = auth.current_user()
    if not n or not auth.has(u, "plans_edit"):
        raise PreventUpdate

    def error(msg):  # 창을 닫지 않고 안내해서 입력한 내용이 남게
        return no_update, ui.note(msg, "danger")

    if not d or not (title or "").strip():
        return error("날짜와 제목을 입력하세요.")
    if end and end < d:
        return error("종료일이 시작일보다 빠릅니다.")
    t1, t2 = (t1 or "")[:5], (t2 or "")[:5]
    if any(t and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in (t1, t2)):
        return error("시간을 다시 입력하세요. (예: 14:00)")
    if t2 and not t1:
        return error("시작 시간도 입력하세요.")
    if t2 and (not end or end == d) and t2 <= t1:
        return error("끝나는 시간이 시작 시간보다 빠릅니다.")
    title = title.strip()
    data = {"year": d[:4], "date": d, "end_date": end or "", "title": title, "category": cat, "description": desc or "",
            "time": t1, "end_time": t2}
    if pid:
        if not _editable_plan(u, pid):
            return error("이미 삭제되었거나 수정할 수 없는 일정입니다.")
        store.update("plans", pid, data)
        sv.audit(u, "일정수정", "plans", pid, f"{d} {title}")
        return ui.note(f"'{title}' 일정을 수정했습니다. ({sv.plan_when(data)})"), ""
    p = store.insert("plans", {**data, "dept_id": auth.current_dept_id(u), "owner": u["name"],
                                "owner_id": u["id"]})
    sv.audit(u, "일정추가", "plans", p["id"], f"{d} {title}")
    return ui.note(f"{d}{' ' + t1 if t1 else ''} '{title}' 일정을 추가했습니다."), ""


def _editable_plan(u, pid):
    p = store.get("plans", pid)
    return p if auth.can_edit_plan(u, p) else None


@callback(Output("dc-fname", "children"), Input("dc-file", "filename"), prevent_initial_call=True)
def fname(f):
    return f"선택한 파일: {f}" if f else ""


@callback(Output("pl-msg", "children", allow_duplicate=True), Input("dc-add", "n_clicks"), State("dc-title", "value"),
          State("dc-cat", "value"), State("dc-year", "value"), State("dc-note", "value"), State("dc-share", "value"),
          State("dc-file", "contents"), State("dc-file", "filename"), prevent_initial_call=True)
def add_doc(n, title, cat, year, note, share, contents, filename):
    u = auth.current_user()
    if not n or not auth.has(u, "docs_upload"):
        raise PreventUpdate
    if not contents:
        return ui.note("파일을 선택하세요.", "danger")
    try:
        fid = sv.save_upload(contents, filename, "document", image=False)
    except Exception as e:
        return ui.note(f"업로드 실패: {e}", "danger", 10000)
    store.insert("documents", {"dept_id": auth.current_dept_id(u), "year": year or str(sv.today().year),
                               "title": (title or "").strip() or filename, "category": cat, "file_id": fid,
                               "file_name": filename, "share_officer": "Y" if share else "N", "uploaded_by": u["name"],
                               "note": note or ""})
    sv.audit(u, "자료업로드", "documents", fid, filename)
    return ui.note("자료를 올렸습니다.")


@callback(Output("pl-msg", "children", allow_duplicate=True), Input({"type": "pl-del", "id": ALL}, "n_clicks"),
          Input({"type": "dc-del", "id": ALL}, "n_clicks"), prevent_initial_call=True)
def delete(c1, c2):
    u = auth.current_user()
    t = ctx.triggered_id
    if not t or not ctx.triggered or not ctx.triggered[0]["value"]:
        raise PreventUpdate
    if t["type"] == "pl-del":
        p = _editable_plan(u, t["id"])
        if not p:
            raise PreventUpdate
        store.delete("plans", p["id"])
        sv.audit(u, "일정삭제", "plans", p["id"], f"{p['date']} {p['title']}")
        return ui.note("일정을 삭제했습니다.")
    d = store.get("documents", t["id"])
    if not d or not (auth.is_full(u) or d.get("uploaded_by") == u["name"]):
        raise PreventUpdate
    store.delete_file(d["file_id"])
    store.delete("documents", d["id"])
    sv.audit(u, "자료삭제", "documents", d["id"], d.get("title"))
    return ui.note("자료를 삭제했습니다.")


# ---------------- 달력 ----------------
def _plans_by_day(dept, first, last):
    out = {}
    for p in sorted(store.find("plans", dept_id=dept), key=sv.plan_key):
        s = sv.parse_date(p["date"])
        e = sv.parse_date(p.get("end_date")) or s
        if not s or e < first or s > last:
            continue
        d = max(s, first)
        while d <= min(e, last):
            out.setdefault(d.isoformat(), []).append(p)
            d += timedelta(days=1)
    for day, rows in out.items():  # 그날의 시각 순서 (종일·이어지는 일정 먼저)
        rows.sort(key=lambda p: p.get("time") or "" if p["date"] == day else "")
    return out


@callback(Output("pl-month", "data"), Input("pl-prev", "n_clicks"), Input("pl-next", "n_clicks"),
          State("pl-month", "data"), prevent_initial_call=True)
def move_month(p, n, cur):
    y, m = map(int, cur.split("-"))
    m += -1 if ctx.triggered_id == "pl-prev" else 1
    if m == 0:
        y, m = y - 1, 12
    elif m == 13:
        y, m = y + 1, 1
    return f"{y}-{m:02d}"


def _cal_title(p, day):
    return f"{p['time']} {p['title']}" if p.get("time") and p["date"] == day else p["title"]


@callback(Output("pl-cal", "children"), Output("pl-month-label", "children"),
          Input("pl-month", "data"), Input("pl-msg", "children"))
def render_calendar(month, _):
    u = auth.current_user()
    if not auth.has(u, "docs") or not month:
        raise PreventUpdate
    y, m = map(int, month.split("-"))
    first = _date(y, m, 1)
    last = _date(y, m, calendar.monthrange(y, m)[1])
    start = first - timedelta(days=(first.weekday() + 1) % 7)  # 일요일 시작
    end = last + timedelta(days=(5 - last.weekday()) % 7)
    by_day = _plans_by_day(auth.current_dept_id(u), start, end)
    today = sv.today()
    head = [html.Div(w, className="cal-head" + (" sun" if i == 0 else " sat" if i == 6 else "")) for i, w in enumerate(WEEK)]
    cells = []
    d = start
    while d <= end:
        evs = by_day.get(d.isoformat(), [])
        cls = "cal-day"
        if d.month != m:
            cls += " other"
        if d == today:
            cls += " today"
        if d.weekday() == 6:
            cls += " sun"
        elif d.weekday() == 5:
            cls += " sat"
        cells.append(html.Div([html.Div(d.day, className="num"),
                               *[html.Div(_cal_title(p, d.isoformat()), className=f"cal-ev bg-{CAT_COLOR.get(p.get('category'), 'secondary')}",
                                          title=f"{sv.plan_when(p)} {p['title']}") for p in evs[:3]],
                               html.Div(f"+{len(evs) - 3}", className="small text-muted") if len(evs) > 3 else None],
                              id={"type": "pl-day", "d": d.isoformat()}, className=cls, n_clicks=0))
        d += timedelta(days=1)
    return html.Div(head + cells, className="cal-grid"), f"{y}년 {m}월"


FORM = [("pl-modal", "is_open"), ("pl-modal-title", "children"), ("pl-day-list", "children"), ("pl-date", "value"),
        ("pl-end", "value"), ("pl-title", "value"), ("pl-desc", "value"), ("pl-time", "value"), ("pl-etime", "value"),
        ("pl-cat", "value"), ("pl-edit", "data"), ("pl-form-title", "children"), ("pl-add", "children")]


@callback(*[Output(i, k) for i, k in FORM], Output("pl-form-msg", "children", allow_duplicate=True),
          Input({"type": "pl-day", "d": ALL}, "n_clicks"), prevent_initial_call=True)
def open_day(clicks):
    u = auth.current_user()
    t = ctx.triggered_id
    if not t or not ctx.triggered or not ctx.triggered[0]["value"] or not auth.has(u, "docs"):
        raise PreventUpdate
    d = t["d"]
    day = sv.parse_date(d)
    evs = _plans_by_day(auth.current_dept_id(u), day, day).get(d, [])
    items = [html.Div([ui.badge(p.get("category", ""), CAT_COLOR.get(p.get("category"), "secondary")),
                       html.B(p["title"]),
                       html.Span(f" ({sv.plan_when(p)})" if p.get("end_date") else f" {sv.plan_when(p, d)}", className="small-muted"),
                       html.Div(p.get("description", ""), className="small text-muted"),
                       _owner(p.get("owner")),
                       html.Div([_edit_button(p, "day"),
                                 dbc.Button("삭제", id={"type": "pl-del", "id": p["id"]}, size="sm", color="link",
                                            className="text-danger p-0")]) if auth.can_edit_plan(u, p) else None], className="mb-2")
             for p in evs] or [html.Div("등록된 일정이 없습니다.", className="text-muted small")]
    title = f"{day.month}월 {day.day}일 ({WEEK[(day.weekday() + 1) % 7]})"
    return True, title, items, d, "", "", "", "", "", "행사", "", _add_title(u), "추가", ""


@callback(*[Output(i, k, allow_duplicate=True) for i, k in FORM], Output("pl-form-msg", "children", allow_duplicate=True),
          Input({"type": "pl-ed", "id": ALL, "at": ALL}, "n_clicks"), prevent_initial_call=True)
def open_edit(clicks):
    """달력의 날짜 창이나 연간 계획 표에서 '수정' → 같은 입력 창에 그 일정을 채움"""
    t = ctx.triggered_id
    if not t or not ctx.triggered or not ctx.triggered[0]["value"]:
        raise PreventUpdate
    p = _editable_plan(auth.current_user(), t["id"])
    if not p:
        raise PreventUpdate
    return (True, "일정 수정", "", p["date"], p.get("end_date", ""), p["title"], p.get("description", ""),
            p.get("time", ""), p.get("end_time", ""), p.get("category") or "기타", p["id"],
            html.Div(_owner(p.get("owner")), className="mb-2"), "저장", "")


@callback(Output("pl-modal", "is_open", allow_duplicate=True), Input("pl-msg", "children"), prevent_initial_call=True)
def close_modal(msg):
    if not msg:
        raise PreventUpdate
    return False

import dash
import dash_bootstrap_components as dbc
from dash import html

import auth
import services as sv
import ui
from data import store

dash.register_page(__name__, path="/alerts", title="결석·심방", name="결석·심방")


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "alerts"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("결석·심방", ui.no_dept())
    students = sv.visible_students(u, dept)
    alerts = sv.absence_alerts(students)
    th = store.setting("absence_alert_weeks")
    esc = store.setting("absence_escalate_weeks")
    cn = sv.class_name_map()
    cards = []
    for a in alerts:
        s = a["student"]
        teachers = ", ".join(t["name"] for t in sv.class_teachers(s.get("class_id")))
        hot = a["level"] == "교역자 보고"
        cards.append(dbc.Card(dbc.CardBody([
            html.Div([ui.avatar(s.get("photo_file_id"), 40),
                      html.Div([html.A(s["name"], href=f"/students/{s['id']}", className="fw-bold"),
                                html.Div(f"{cn.get(s.get('class_id'), '')} · 담당 {teachers or '-'}", className="small-muted")],
                               className="ms-2 flex-grow-1"),
                      ui.badge(f"{a['streak']}회 연속 결석", "danger" if hot else "warning")],
                     className="d-flex align-items-center"),
            html.Div([ui.badge(a["level"], "danger" if hot else "secondary"),
                      html.Span(f"결석 시작 {a['since']} · 마지막 출석 {a['last_present'] or '-'} · "
                                f"기간 중 심방 {a['visit_count']}회", className="small-muted")], className="mt-2"),
            html.Div([ui.tel(s.get("phone")), html.Span(" "),
                      html.Span("어머니 ", className="small-muted ms-2") if s.get("mother_phone") else None,
                      ui.tel(s.get("mother_phone"))], className="mt-1 small"),
            dbc.Button("심방 기록하기", href=f"/students/{s['id']}", size="sm", color="outline-primary", className="mt-2"),
        ]), className=f"mb-2 shadow-sm alert-row {'' if hot else 'warn'}"))
    if not cards:
        cards = [dbc.Alert("현재 결석 알림 대상 학생이 없습니다. 🙏", color="success")]
    ids = {s["id"] for s in students}
    names = {s["id"]: s["name"] for s in students}
    visits = sorted([v for v in store.all("visits") if v["student_id"] in ids], key=lambda v: v["date"], reverse=True)[:20]
    vrows = [[v["date"], html.A(names.get(v["student_id"], ""), href=f"/students/{v['student_id']}"), v["method"],
              (v.get("content") or "")[:40], v.get("by", "")] for v in visits]
    guide = dbc.Alert([html.B("알림 기준: "), f"사유 없는 결석이 {th}회 이상 이어지면 담당교사 확인, {esc}회 이상이면 교역자 보고로 표시됩니다. ",
                       "심방에서 '특이사항(결석 사유) 확인됨'을 체크하거나 출석체크 때 사유를 적으면 알림에서 빠집니다."],
                      color="light", className="small")
    return ui.page(f"{auth.current_year()}학년도 결석 알림·심방", guide, html.Div(cards), html.H6("최근 심방 기록", className="fw-bold mt-4"),
                   ui.table(["날짜", "학생", "방법", "내용", "기록자"], vrows) if vrows else html.Div("기록 없음", className="text-muted small"))

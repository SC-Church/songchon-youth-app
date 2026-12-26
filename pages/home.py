import dash
import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html

import auth
import config
import services as sv
import ui
from data import store

dash.register_page(__name__, path="/", title="홈", name="홈")


def layout(**_):
    u = auth.current_user()
    if not u:
        return html.Div()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("홈", ui.no_dept())
    children = []
    if auth.is_full(u) and auth.check_pw(u.get("password_hash"), "admin1234"):
        children.append(dbc.Alert(["초기 비밀번호를 사용 중입니다. ",
                                   html.A("내 정보", href="/me"), "에서 비밀번호를 바꿔주세요."],
                                  color="danger"))
    if u.get("student_id") and auth.check_pw(u.get("password_hash"), config.INITIAL_PASSWORD):
        children.append(dbc.Alert(["처음 비밀번호를 사용 중입니다. ", html.A("내 정보", href="/me"),
                                   "에서 나만 아는 비밀번호로 바꿔주세요."], color="warning"))
    cards = []
    if auth.has(u, "students"):
        students = sv.visible_students(u, dept)
        class_ids = {c["id"] for c in auth.visible_classes(u, dept, include_inactive=True)}
        weekly = sv.weekly_summary(dept, class_ids, 12)
        last = weekly[-1] if weekly else None
        alerts = sv.absence_alerts(students)
        newcomers = [s for s in students if s.get("status") == "새친구"]
        cards += [
            dbc.Col(ui.stat_card("재적 학생", f"{len(students)}명", "졸업·이동 제외", "bi-people", href="/students"), xs=6, md=3),
            dbc.Col(ui.stat_card("최근 출석", f"{last['present']}명" if last else "-",
                                 f"{last['date']} · {round(100 * last['present'] / max(1, last['total']))}%" if last else "기록 없음",
                                 "bi-check2-circle", "success", href="/attendance"), xs=6, md=3),
            dbc.Col(ui.stat_card("결석 알림", f"{len(alerts)}명", "연속 결석·심방 필요", "bi-bell",
                                 "danger" if alerts else "secondary", href="/alerts"), xs=6, md=3),
            dbc.Col(ui.stat_card("새친구", f"{len(newcomers)}명", "정착 관리 중", "bi-person-plus", "info",
                                 href="/newcomers"), xs=6, md=3),
        ]
        children.append(dbc.Row(cards, className="g-2 mb-3"))
        if weekly:
            fig = go.Figure(go.Bar(x=[w["date"][5:] for w in weekly], y=[w["present"] for w in weekly],
                                   marker_color="#3b7ddd",
                                   text=[f"{w['present']}" for w in weekly], textposition="outside",
                                   hovertemplate="%{x}<br>출석 %{y}명<extra></extra>"))
            fig.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=220, plot_bgcolor="white",
                              paper_bgcolor="white", yaxis=dict(showgrid=True, gridcolor="#eef1f5"),
                              xaxis=dict(type="category"))
            children.append(dbc.Card(dbc.CardBody([html.Div("주별 출석 인원 (최근 12주)", className="fw-bold mb-2"),
                                                   dcc.Graph(figure=fig, config={"displayModeBar": False})]),
                                     className="mb-3 shadow-sm"))
        if alerts:
            cn = sv.class_name_map()
            children.append(dbc.Card(dbc.CardBody([
                html.Div([html.Span("결석 알림", className="fw-bold"),
                          html.A("전체 보기", href="/alerts", className="small")],
                         className="d-flex justify-content-between mb-2"),
                *[html.Div([html.A(a["student"]["name"], href=f"/students/{a['student']['id']}", className="fw-bold me-2"),
                            html.Span(cn.get(a["student"]["class_id"], ""), className="small-muted me-2"),
                            ui.badge(f"{a['streak']}주 연속", "danger" if a["level"] == "교역자 보고" else "warning")])
                  for a in alerts[:5]]]), className="mb-3 shadow-sm"))
        bdays = sv.upcoming_birthdays(students, 7)
        if bdays:
            children.append(dbc.Card(dbc.CardBody([
                html.Div("🎂 이번 주 생일", className="fw-bold mb-2"),
                *[html.Div(f"{d.month}/{d.day} {s['name']}") for d, s in bdays]]), className="mb-3 shadow-sm"))
    # 일정
    t = sv.today().isoformat()
    plans = sorted([p for p in store.find("plans", dept_id=dept) if (p.get("end_date") or p["date"]) >= t],
                   key=sv.plan_key)[:5]
    children.append(dbc.Card(dbc.CardBody([
        html.Div([html.Span("다가오는 일정", className="fw-bold"), html.A("연간 계획", href="/plans", className="small")],
                 className="d-flex justify-content-between mb-2"),
        *([html.Div([html.Span(p["date"][5:], className="badge bg-light text-dark me-2"),
                     html.Span(p["time"] + " ", className="small text-muted") if p.get("time") else None, p["title"]], className="mb-1")
           for p in plans] or [html.Div("등록된 일정이 없습니다.", className="text-muted small")])]),
        className="mb-3 shadow-sm"))
    if auth.has(u, "budget_all"):
        y = auth.current_year()
        budget = sum(sv.to_int(b["amount"]) for b in store.find("budget_items", dept_id=dept, year=y))
        spent = sum(sv.to_int(e["amount"]) for e in store.find("expenses", dept_id=dept, year=y) if e["status"] == "승인")
        exps = store.find("expenses", dept_id=dept)
        first, second = (sum(e["status"] == st for e in exps) for st in ("요청", "1차승인"))
        mine = sum(auth.can_approve_expense(u, e) for e in exps)
        children.append(dbc.Card(dbc.CardBody([
            html.Div([html.Span(f"{y}년 예산", className="fw-bold"), html.A("예산 관리", href="/budget", className="small")],
                     className="d-flex justify-content-between mb-2"),
            html.Div(f"예산 {sv.won(budget)} · 집행 {sv.won(spent)} ({round(100 * spent / max(1, budget))}%)"),
            dbc.Progress(value=min(100, 100 * spent / max(1, budget)), className="my-2", style={"height": "8px"}),
            html.Div(f"승인 대기: 회계 1차 {first}건 · 부장집사 2차 {second}건", className="small text-muted"),
            html.A(f"내가 승인할 집행 {mine}건", href="/budget", className="small fw-bold text-danger") if mine else None]), className="mb-3 shadow-sm"))
    hero = html.Div(html.Div([
        html.Div(auth.ROLES.get(u["role"], ""), className="role"),
        html.H2(f"안녕하세요, {u['name']}님"),
        html.Div(sv.today().strftime("%Y년 %m월 %d일") + f" · {auth.current_year()}학년도", className="small", style={"opacity": .85}),
        html.Div(["너는 마음을 다하여 여호와를 신뢰하고 네 명철을 의지하지 말라. 너는 범사에 그를 인정하라 그리하면 네 길을 지도하시리라", html.Small("잠언 3장 5~6절")], className="verse"),
    ], className="hero-inner"), className="hero")
    return html.Div([hero, *children], className="page")

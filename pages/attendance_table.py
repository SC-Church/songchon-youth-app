"""출석표: 반별로 행=학생, 열=날짜(월/일), 칸 색깔=출석 상태."""
import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, callback, clientside_callback, dcc, html
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data.schema import ATTENDANCE_STATUS, PRESENT_STATUS

dash.register_page(__name__, path="/attendance/table", title="출석표", name="출석표")

RECENT = 12   # 기본으로 보여줄 최근 예배 횟수
# 색을 구분하기 어려운 경우를 위해 칸에 기호도 함께 표시
MARK = {"출석": ("st-present", "○"), "결석": ("st-absent", "×"), "지각": ("st-late", "△"),
        "온라인": ("st-online", "온"), "기타": ("st-etc", "기")}


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "attendance_view"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("출석표", ui.no_dept())
    year = auth.current_year()
    classes = auth.visible_classes(u, dept)
    if not classes:
        return ui.page("출석표", dbc.Alert(f"{year}학년도에 담당 반이 없습니다. 상단에서 학년도를 확인하거나 "
                                         "관리자에게 반 배정을 요청하세요.", color="info"))
    sv.audit(u, "출석표조회", "attendance", "", f"{year}학년도")
    months = sorted({d[:7] for d in sv.attendance_dates(dept, year)}, reverse=True)
    periods = [{"label": f"최근 {RECENT}회", "value": "recent"}, {"label": "학년도 전체", "value": "all"}] + \
              [{"label": f"{m[:4]}년 {int(m[5:])}월", "value": m} for m in months]
    all_label = "전체 반" if auth.class_scope_all(u) else "담당 반 전체"
    legend = html.Div([html.Span([html.Span(MARK[s][1], className=f"att-mark {MARK[s][0]}"), s], className="me-3")
                       for s in ATTENDANCE_STATUS] +
                      [html.Span([html.Span("", className="att-mark st-none"), "미체크"])],
                      className="small mb-3 att-legend")
    return ui.page("출석표", dbc.Row([
        dbc.Col(dbc.Select(id="at-class", options=[{"label": all_label, "value": "all"}] + ui.opts(classes), value="all"), xs=6, md=3),
        dbc.Col(dbc.Select(id="at-period", options=periods, value="recent"), xs=6, md=3),
    ], className="g-2 mb-2"), legend, dcc.Loading(html.Div(id="at-body")),
        html.Div(id="at-scrolled", style={"display": "none"}),
        actions=[dbc.Button("출석체크", href="/attendance", color="outline-primary", size="sm")]
        if auth.has(u, "attendance") else None,
        subtitle=f"{year}학년도 반 기준")


def _cell(rec):
    status = (rec or {}).get("status")
    if not status:
        return html.Td("", className="st-none", title="미체크")
    cls, mark = MARK.get(status, MARK["기타"])
    reason = rec.get("reason")
    return html.Td(mark, className=cls, title=f"{status} - {reason}" if reason else status)


def _class_table(c, students, dates, recs):
    head = html.Thead(html.Tr([html.Th("이름", className="att-name")] +
                              [html.Th(f"{int(d[5:7])}/{int(d[8:10])}", title=d) for d in dates]))
    body = [html.Tr([html.Th(html.A(s["name"], href=f"/students/{s['id']}", className="text-reset"),
                             className="att-name")] +
                    [_cell(recs.get((s["id"], d))) for d in dates]) for s in students]
    present = [sum(1 for s in students if recs.get((s["id"], d), {}).get("status") in PRESENT_STATUS) for d in dates]
    foot = html.Tfoot(html.Tr([html.Th("출석 인원", className="att-name")] + [html.Td(n) for n in present]))
    enrolled = sum(1 for s in students if s.get("status") not in ("졸업", "이동"))
    return html.Div([
        html.Div([html.Span(c["name"], className="fw-bold me-2"), ui.badge(f"재적 {enrolled}")], className="mb-2"),
        html.Div(html.Table([head, html.Tbody(body), foot], className="att-table"), className="att-scroll"),
    ], className="att-row mb-3")


@callback(Output("at-body", "children"), Input("at-class", "value"), Input("at-period", "value"))
def render(cid, period):
    u = auth.current_user()
    if not u:
        raise PreventUpdate
    if not auth.has(u, "attendance_view"):
        return ui.denied()
    dept, year = auth.current_dept_id(u), auth.current_year()
    if not dept:
        return ui.no_dept()
    classes = [c for c in auth.visible_classes(u, dept) if cid in (None, "", "all") or c["id"] == cid]
    dates = sv.attendance_dates(dept, year)
    if period == "recent":
        dates = dates[-RECENT:]
    elif period != "all":
        dates = [d for d in dates if d.startswith(period or "")]
    if not dates:
        return dbc.Alert("출석 기록이 없습니다.", color="light")
    students = sv.visible_students(u, dept, include_left=True, year=year)
    recs = sv.attendance_grid({s["id"] for s in students}, dates)
    recorded = {sid for sid, _ in recs}
    out = []
    for c in classes:
        # 졸업·이동한 학생은 이 기간에 기록이 있을 때만 표시
        rows = [s for s in students if s.get("class_id") == c["id"]
                and (s.get("status") not in ("졸업", "이동") or s["id"] in recorded)]
        if rows:
            out.append(_class_table(c, rows, dates, recs))
    return out or dbc.Alert("반에 학생이 없습니다.", color="light")


# 날짜가 많으면 가장 최근 날짜(오른쪽 끝)가 먼저 보이도록 넘겨 둠
clientside_callback(
    """function(_) {
        setTimeout(function() {
            document.querySelectorAll(".att-scroll").forEach(function(e) { e.scrollLeft = e.scrollWidth; });
        }, 100);
        return "";
    }""",
    Output("at-scrolled", "children"), Input("at-body", "children"))

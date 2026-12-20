"""주일 예배 보고서: 예배 현황, 교사 출결, 학생 출결(자동), 공유사항, 행사, 헌금 입력 → PDF 출력."""
import dash
import dash_bootstrap_components as dbc
from dash import ALL, Input, Output, State, callback, ctx, html
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store

dash.register_page(__name__, path="/report", title="예배보고서", name="예배보고서")

FIELDS = [("prayer", "기도"), ("preacher", "설교"), ("scripture", "본문 (말씀)"), ("sermon_title", "제목 (주제)")]


def layout(date=None, **_):
    u = auth.current_user()
    if not auth.has(u, "report"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("예배보고서", ui.no_dept())
    d = date or sv.default_date(auth.current_year())
    actions = [dbc.Button([html.I(className="bi bi-save me-1"), "저장"], id="rp-save", color="primary", size="sm"),
               dbc.Button([html.I(className="bi bi-file-earmark-pdf me-1"), "PDF 출력"], id="rp-print",
                          href=f"/report/print?date={d}", target="_blank", external_link=True,
                          color="danger", size="sm",
                          style=None if auth.has(u, "report_edit") else {"display": "none"})]
    return ui.page("주일 예배보고서",
                   dbc.Input(id="rp-date", type="date", value=d, className="mb-2", style={"maxWidth": "180px"}),
                   html.Div(id="rp-msg"), html.Div(id="rp-body"),
                   dbc.Button([html.I(className="bi bi-save me-1"), "저장"], id="rp-save2", color="primary",
                              className="w-100 mt-2 mb-3"),
                   actions=actions,
                   subtitle=f"{auth.current_year()}학년도 반·교사 기준 · 학생 출결과 반 메모는 출석체크에서 자동으로 들어옵니다.")


def _card(title, *children, extra=None):
    head = html.Div([html.Span(title, className="fw-bold"), extra or ""],
                    className="d-flex justify-content-between align-items-center mb-2")
    return dbc.Card(dbc.CardBody([head, *children]), className="mb-3 shadow-sm")


def _lines(items, bullet="○"):
    if not items:
        return html.Div("없음", className="small text-muted")
    return html.Div([html.Div(f"{bullet} {x}", className="small") for x in items], className="mb-2")


@callback(Output("rp-body", "children"), Output("rp-print", "href"),
          Input("rp-date", "value"), Input("rp-msg", "children"))
def render(d, _):
    u = auth.current_user()
    if not d or not auth.has(u, "report"):
        raise PreventUpdate
    dept = auth.current_dept_id(u)
    year = auth.current_year()
    data = sv.report_data(dept, d, year)
    rep = data["report"]
    edit = auth.has(u, "report_edit")
    cards = []
    if edit:
        default_preacher = f"{data['pastor']} 전도사님" if data["pastor"] else ""
        cards.append(_card("예배 현황", dbc.Row([
            ui.field(label, dbc.Input(id={"type": "rp-f", "k": k},
                                      value=rep.get(k) or (default_preacher if k == "preacher" else "")), md=6, width=12)
            for k, label in FIELDS]),
            html.A("설교문 등록은 '설교' 화면에서", href=f"/sermons?date={d}", className="small")))
        st_att = sv.staff_attendance_on(dept, d)
        st_rows = []
        for label, s in sv.report_staff(dept, year):
            cur = st_att.get(s["id"])
            st_rows.append(dbc.Row([
                dbc.Col(html.Div([html.Span(label, className="badge bg-light text-dark me-1"), s["name"]]),
                        xs=12, md=4, className="pt-1"),
                dbc.Col(dbc.RadioItems(id={"type": "rp-st", "sid": s["id"]}, value=(cur or {}).get("status"),
                                       options=[{"label": "출석", "value": "출석"}, {"label": "결석", "value": "결석"}],
                                       inline=True), xs=5, md=3, className="pt-1"),
                dbc.Col(dbc.Input(id={"type": "rp-sr", "sid": s["id"]}, value=(cur or {}).get("reason", ""),
                                  placeholder="결석사유", size="sm"), xs=7, md=5),
            ], className="g-1 py-1 border-bottom"))
        cards.append(_card(f"교사 출결 (출석 {data['staff_present']} / {data['staff_total']}명)",
                           *(st_rows or [html.Div("교사가 없습니다.", className="text-muted small")]),
                           extra=dbc.Button("모두 출석", id="rp-st-all", size="sm", color="outline-success")))
        rows = []
        for c in data["classes"]:
            warn = "" if c["checked"] >= c["enrolled"] else ui.badge(f"미체크 {c['enrolled'] - c['checked']}", "warning")
            rows.append([html.Span([c["name"], " ", warn]), c["enrolled"], c["present"],
                         html.Span(", ".join(c["present_names"]), className="small"),
                         html.Span(", ".join(c["absent_names"]), className="small text-danger")])
        rows.append(["새친구", "",
                     dbc.Input(id={"type": "rp-f", "k": "newcomer_count"}, type="number", min=0, step=1, size="sm",
                               value=rep.get("newcomer_count", ""), placeholder=str(data["newcomer_auto"]),
                               style={"width": "72px"}),
                     html.Span("반에 없는 새친구 인원을 입력하고 저장하세요 (빈칸이면 자동)", className="small text-muted"), ""])
        rows.append([html.B("계"), html.B(data["enrolled_total"]), html.B(data["present_total"]), "", ""])
        cards.append(_card("학생 출결 (출석체크에서 자동)", ui.table(["반", "재적", "출석", "출석", "결석"], rows),
                           extra=html.A("출석체크", href=f"/attendance?date={d}", className="small")))
        auto_notes = [n for n in data["notes"] if n not in (rep.get("notes") or "").splitlines()]
        cards.append(_card("새가족 현황 및 기타 공유사항",
                           html.Div("반 메모·새친구 (자동)", className="small text-muted"), _lines(auto_notes),
                           dbc.Textarea(id={"type": "rp-f", "k": "notes"}, value=rep.get("notes", ""), rows=3,
                                        placeholder="추가로 공유할 내용 (한 줄에 하나씩)")))
        plans = [f"{sv.korean_md(p['date'])} {p['title']}" for p in sv.upcoming_plans(dept, d)]
        cards.append(_card("행사 및 계획",
                           html.Div("달력에 등록된 일정 (5주 이내, 자동)", className="small text-muted"),
                           _lines(plans, "-"),
                           dbc.Textarea(id={"type": "rp-f", "k": "events"}, value=rep.get("events", ""), rows=2,
                                        placeholder="달력 외에 적을 내용 (한 줄에 하나씩)"),
                           extra=html.A("달력에서 일정 등록", href="/plans", className="small")))
    if auth.has(u, "offering_edit"):
        offs = sv.offerings_on(dept, d)
        kinds = sv.offering_kinds() + [k for k in offs if k not in sv.offering_kinds()]
        orows = [dbc.Row([
            dbc.Col(html.Div(k, className="pt-1"), xs=4, md=3),
            dbc.Col(dbc.InputGroup([dbc.Input(id={"type": "rp-oc", "k": k}, type="number", min=0,
                                              value=offs.get(k, {}).get("count", "")),
                                    dbc.InputGroupText("명")], size="sm"), xs=3, md=3),
            dbc.Col(dbc.InputGroup([dbc.Input(id={"type": "rp-oa", "k": k}, type="number", min=0, step=1000,
                                              value=offs.get(k, {}).get("amount", "")),
                                    dbc.InputGroupText("원")], size="sm"), xs=5, md=4),
        ], className="g-1 mb-1") for k in kinds]
        cards.append(_card("주일 헌금 현황", *orows,
                           html.Div(f"총 {sv.won(data['offering_total'])}", className="fw-bold text-end mt-2")))
    return cards, f"/report/print?date={d}"


@callback(Output({"type": "rp-st", "sid": ALL}, "value"), Input("rp-st-all", "n_clicks"),
          State({"type": "rp-st", "sid": ALL}, "value"), prevent_initial_call=True)
def all_present(n, values):
    if not n:
        raise PreventUpdate
    return [v or "출석" for v in values]


@callback(Output("rp-msg", "children"), Input("rp-save", "n_clicks"), Input("rp-save2", "n_clicks"),
          State("rp-date", "value"),
          State({"type": "rp-f", "k": ALL}, "value"), State({"type": "rp-f", "k": ALL}, "id"),
          State({"type": "rp-st", "sid": ALL}, "value"), State({"type": "rp-st", "sid": ALL}, "id"),
          State({"type": "rp-sr", "sid": ALL}, "value"),
          State({"type": "rp-oc", "k": ALL}, "value"), State({"type": "rp-oa", "k": ALL}, "value"),
          State({"type": "rp-oc", "k": ALL}, "id"), prevent_initial_call=True)
def save(n1, n2, d, fvals, fids, svals, sids, sreasons, ocs, oas, oids):
    if not (n1 or n2) or not ctx.triggered or not d:
        raise PreventUpdate
    u = auth.current_user()
    if not auth.has(u, "report"):
        raise PreventUpdate
    dept = auth.current_dept_id(u)
    try:
        if auth.has(u, "report_edit"):
            if fids:
                sv.save_report(u, dept, d, {i["k"]: str("" if v is None else v).strip() for i, v in zip(fids, fvals)})
            sv.save_staff_attendance(u, dept, d, {i["sid"]: (v, (r or "").strip())
                                                  for i, v, r in zip(sids, svals, sreasons)})
        if auth.has(u, "offering_edit") and oids:
            sv.save_offerings(u, dept, d, {i["k"]: (c, a) for i, c, a in zip(oids, ocs, oas)})
    except Exception as e:
        return ui.note(f"저장 실패: {e}", "danger", 8000)
    sv.audit(u, "예배보고서저장", "reports", "", d)
    return ui.note("저장했습니다.")

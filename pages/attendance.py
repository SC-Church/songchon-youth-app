import dash
import dash_bootstrap_components as dbc
from dash import ALL, Input, Output, State, callback, ctx, html, no_update
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store
from data.schema import ATTENDANCE_STATUS, PRESENT_STATUS

dash.register_page(__name__, path="/attendance", title="출석체크", name="출석체크")

BTN = {"출석": "success", "결석": "danger", "지각": "warning", "온라인": "info", "기타": "secondary"}


def layout(class_id=None, date=None, **_):
    u = auth.current_user()
    if not auth.has(u, "attendance_view"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("출석체크", ui.no_dept())
    classes = auth.visible_classes(u, dept)
    if not classes:
        return ui.page("출석체크", dbc.Alert(f"{auth.current_year()}학년도에 담당 반이 없습니다. 상단에서 학년도를 확인하거나 "
                                             "관리자에게 반 배정을 요청하세요.", color="info"))
    cid = class_id if class_id in {c["id"] for c in classes} else classes[0]["id"]
    year = auth.current_year()
    d = date or sv.default_date(year)
    controls = dbc.Row([
        dbc.Col(dbc.Input(id="att-date", type="date", value=d), xs=6, md=3),
        dbc.Col(dbc.Select(id="att-class", options=ui.opts(classes), value=cid), xs=6, md=4),
        dbc.Col(html.Div([
            dbc.Button("모두 출석", id="att-all", color="outline-success", size="sm", className="me-2"),
            dbc.Button([html.I(className="bi bi-save me-1"), "저장"], id="att-save", color="primary",
                       disabled=not auth.has(u, "attendance")),
        ], className="d-flex justify-content-end"), xs=12, md=5, className="mt-2 mt-md-0"),
    ], className="g-2 mb-2")
    extra = [html.Div(id="att-overview", style={"display": "none"})]
    if auth.is_full(u) or u["role"] == "viewer":
        extra = [html.Hr(), html.Div("반별 출석 체크 현황", className="fw-bold mb-2"),
                 html.Div(id="att-overview")]
    return ui.page("출석체크", controls, html.Div(id="att-msg"), html.Div(id="att-summary", className="mb-2"),
                   html.Div(id="att-list"),
                   html.Div([dbc.Label("반 메모 · 새가족 현황 (예배보고서 공유사항에 들어갑니다)",
                                       className="small text-muted mb-1"),
                             dbc.Textarea(id="att-memo", rows=3, disabled=not auth.has(u, "attendance"),
                                          placeholder="예: 나온유 타교회에서 예배 / 새친구 권유빈 - 대성여고 2학년")],
                            className="att-row"),
                   dbc.Button([html.I(className="bi bi-save me-1"), "저장"], id="att-save2", color="primary",
                              className="w-100 mt-2 mb-3", disabled=not auth.has(u, "attendance")),
                   *extra,
                   actions=[dbc.Button([html.I(className="bi bi-table me-1"), "출석표"], href="/attendance/table",
                                       color="outline-primary", size="sm"),
                            dbc.Button("새친구 등록", href="/newcomers", color="outline-primary", size="sm")],
                   subtitle=f"{year}학년도 반 기준")


def _row(s, rec, editable):
    status = rec.get("status") if rec else None
    return html.Div([
        html.Div([ui.avatar(s.get("photo_file_id"), 38),
                  html.Div([html.A(s["name"], href=f"/students/{s['id']}", className="fw-bold text-reset"),
                            html.Span(" 새친구", className="badge bg-info ms-1") if s.get("status") == "새친구" else None],
                           className="ms-2 flex-grow-1")], className="d-flex align-items-center mb-2"),
        dbc.RadioItems(id={"type": "att-st", "sid": s["id"]}, value=status,
                       options=[{"label": x, "value": x, "disabled": not editable} for x in ATTENDANCE_STATUS],
                       className="att-radio", inputClassName="btn-check",
                       labelClassName="btn btn-outline-secondary btn-sm", inline=True),
        dbc.Input(id={"type": "att-rs", "sid": s["id"]}, value=(rec or {}).get("reason", ""),
                  placeholder="사유 (결석 사유를 적으면 결석알림에서 제외)", size="sm", className="mt-2",
                  disabled=not editable),
    ], className="att-row")


@callback(Output("att-list", "children"), Output("att-summary", "children"), Output("att-memo", "value"),
          Input("att-date", "value"), Input("att-class", "value"))
def load(d, cid):
    u = auth.current_user()
    if not d or not cid or not u:
        raise PreventUpdate
    c = store.get("classes", cid)
    if not c or c["dept_id"] not in auth.allowed_dept_ids(u):
        return ui.denied(), "", ""
    if not auth.class_scope_all(u) and cid not in auth.my_class_ids(u):
        return ui.denied(), "", ""
    students = [s for s in store.find("students", class_id=cid) if s.get("status") not in ("졸업", "이동")]
    students.sort(key=lambda s: s["name"])
    recs = {r["student_id"]: r for r in sv.attendance_on(d)}
    editable = auth.can_attend_class(u, cid)
    rows = [_row(s, recs.get(s["id"]), editable) for s in students]
    if not rows:
        rows = [dbc.Alert("이 반에 학생이 없습니다.", color="light")]
    done = sum(1 for s in students if s["id"] in recs)
    present = sum(1 for s in students if recs.get(s["id"], {}).get("status") in PRESENT_STATUS)
    summ = html.Div([ui.badge(f"재적 {len(students)}", "secondary"), ui.badge(f"체크 {done}", "primary"),
                     ui.badge(f"출석 {present}", "success")])
    memo = sv.class_notes_on(c["dept_id"], d).get(cid, {}).get("memo", "")
    return rows, summ, memo


@callback(Output({"type": "att-st", "sid": ALL}, "value"), Input("att-all", "n_clicks"),
          State({"type": "att-st", "sid": ALL}, "value"), prevent_initial_call=True)
def all_present(n, values):
    if not n:
        raise PreventUpdate
    return [v or "출석" for v in values]


@callback(Output("att-msg", "children"), Output("att-summary", "children", allow_duplicate=True),
          Input("att-save", "n_clicks"), Input("att-save2", "n_clicks"),
          State("att-date", "value"), State("att-class", "value"),
          State({"type": "att-st", "sid": ALL}, "value"), State({"type": "att-st", "sid": ALL}, "id"),
          State({"type": "att-rs", "sid": ALL}, "value"), State("att-memo", "value"), prevent_initial_call=True)
def save(n1, n2, d, cid, statuses, ids, reasons, memo):
    if not (n1 or n2):
        raise PreventUpdate
    u = auth.current_user()
    if not auth.can_attend_class(u, cid):
        return ui.note("이 반의 출석을 저장할 권한이 없습니다.", "danger"), no_update
    c = store.get("classes", cid)
    marks = {i["sid"]: (st, rs) for i, st, rs in zip(ids, statuses, reasons) if st}
    try:
        ins, upd = sv.save_attendance(u, d, c["dept_id"], cid, marks)
        sv.save_class_note(u, c["dept_id"], cid, d, memo)
    except Exception as e:
        return ui.note(f"저장 실패: {e}", "danger", 8000), no_update
    missing = len(ids) - len(marks)
    msg = f"저장했습니다 (신규 {ins}건, 수정 {upd}건)."
    if missing:
        msg += f" 체크하지 않은 학생 {missing}명은 저장되지 않았습니다."
    present = sum(1 for st in statuses if st in PRESENT_STATUS)
    summ = html.Div([ui.badge(f"재적 {len(ids)}", "secondary"), ui.badge(f"체크 {len(marks)}", "primary"),
                     ui.badge(f"출석 {present}", "success")])
    return ui.note(msg, "success" if not missing else "warning"), summ


@callback(Output("att-overview", "children"), Input("att-date", "value"), Input("att-msg", "children"))
def overview(d, _):
    u = auth.current_user()
    dept = auth.current_dept_id(u)
    if not d or not dept or not (auth.is_full(u) or u["role"] == "viewer"):
        raise PreventUpdate
    classes = auth.visible_classes(u, dept)
    recs = sv.attendance_on(d, dept_id=dept)
    rows = []
    for c in classes:
        enrolled = len([s for s in store.find("students", class_id=c["id"]) if s.get("status") not in ("졸업", "이동")])
        rc = [r for r in recs if r["class_id"] == c["id"]]
        pres = sum(1 for r in rc if r["status"] in PRESENT_STATUS)
        state = ui.badge("완료", "success") if rc and len(rc) >= enrolled else (
            ui.badge("일부", "warning") if rc else ui.badge("미체크", "danger"))
        rows.append([c["name"], enrolled, len(rc), pres, state])
    tot = [html.B("합계"), sum(r[1] for r in rows), sum(r[2] for r in rows), sum(r[3] for r in rows), ""]
    return ui.table(["반", "재적", "체크", "출석", "상태"], rows + [tot])

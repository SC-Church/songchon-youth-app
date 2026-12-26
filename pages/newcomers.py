import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, callback, dcc, html, no_update, ALL, ctx
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store
from data.base import now_str
from data.schema import NEWCOMER_STAGES

dash.register_page(__name__, path="/newcomers", title="새친구", name="새친구")


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "newcomers"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("새친구", ui.no_dept())
    classes = auth.visible_classes(u, dept)
    year = auth.current_year()
    staff = [s for s in store.all("staff") if s.get("active") != "N" and not s.get("student_id") and auth.in_year(s, year) and
             (not s.get("dept_ids") or dept in s["dept_ids"].split(","))]
    form = None
    if auth.has(u, "students_edit"):
        form = dbc.Card(dbc.CardBody([
            html.Div("새친구 등록", className="fw-bold mb-2"),
            dbc.Row([
                ui.field("이름 *", dbc.Input(id="nc-name"), md=4, width=6),
                ui.field("성별", dbc.Select(id="nc-gender", options=ui.list_opts(["남", "여"])), md=2, width=6),
                ui.field("학교/학년", dbc.Input(id="nc-school", placeholder="예: 새빛중 2"), md=3, width=6),
                ui.field("전화번호", dbc.Input(id="nc-phone", type="tel"), md=3, width=6),
                ui.field("보호자 연락처", dbc.Input(id="nc-parent", type="tel"), md=4, width=6),
                ui.field("첫 방문일", dbc.Input(id="nc-date", type="date", value=sv.default_date(year)), md=3, width=6),
                ui.field("인도자(전도한 사람)", dbc.Input(id="nc-inviter"), md=3, width=6),
                ui.field("배정 반(임시)", dbc.Select(id="nc-class", options=ui.opts(classes, empty="미배정"), value=""), md=3, width=6),
                ui.field("정착 담당", dbc.Select(id="nc-care", options=ui.opts(staff, empty="-"), value=""), md=3, width=6),
            ]),
            dbc.Button("등록", id="nc-add", color="primary", size="sm"),
        ]), className="mb-3 bg-light")
    return ui.page(f"{year}학년도 새친구 정착 관리", form, html.Div(id="nc-msg", className="mb-2"),
                   dbc.Select(id="nc-filter", options=[{"label": "진행 중", "value": "open"}, {"label": "전체", "value": "all"}],
                              value="open", className="mb-2", style={"maxWidth": "160px"}),
                   html.Div(id="nc-list"))


def _list(u, mode):
    dept = auth.current_dept_id(u)
    visible = {s["id"]: s for s in sv.visible_students(u, dept, include_left=True)}
    rows = [n for n in store.find("newcomers", dept_id=dept) if n["student_id"] in visible]
    if mode == "open":
        rows = [n for n in rows if n.get("stage") not in ("반배정완료", "중단")]
    rows.sort(key=lambda n: n.get("first_visit", ""), reverse=True)
    sn = sv.staff_name_map()
    cn = sv.class_name_map()
    editable = auth.has(u, "students_edit")
    out = []
    for n in rows:
        s = visible[n["student_id"]]
        p = sv.newcomer_progress(n)
        out.append(dbc.Card(dbc.CardBody([
            html.Div([html.A(s["name"], href=f"/students/{s['id']}", className="fw-bold me-2"),
                      ui.badge(n.get("stage") or "등록", "info"),
                      ui.badge("정착 기준 충족", "success") if p["settled"] else None], className="mb-1"),
            html.Div(f"첫 방문 {n.get('first_visit')} · 인도자 {n.get('inviter') or '-'} · 담당 {sn.get(n.get('care_staff_id'), '-')}"
                     f" · 반 {cn.get(s.get('class_id'), '미배정')}", className="small-muted"),
            html.Div([html.Span(f"정착 체크: {p['weeks']}주 중 {p['elapsed']}주 경과, 출석 {p['count']}/{p['need']}회",
                                className="small"),
                      dbc.Progress(value=min(100, 100 * p["count"] / max(1, p["need"])), style={"height": "6px"},
                                   color="success" if p["settled"] else "info", className="mt-1")], className="mt-2"),
            html.Div([dbc.Select(id={"type": "nc-stage", "id": n["id"]}, options=ui.list_opts(NEWCOMER_STAGES),
                                 value=n.get("stage") or "등록", size="sm", style={"maxWidth": "150px"}),
                      ], className="mt-2") if editable else None,
        ]), className="mb-2 shadow-sm"))
    return out or [dbc.Alert("새친구가 없습니다.", color="light")]


@callback(Output("nc-list", "children"), Input("nc-filter", "value"))
def render(mode):
    return _list(auth.current_user(), mode)


@callback(Output("nc-msg", "children"), Output("nc-list", "children", allow_duplicate=True),
          Input("nc-add", "n_clicks"),
          State("nc-name", "value"), State("nc-gender", "value"), State("nc-school", "value"), State("nc-phone", "value"),
          State("nc-parent", "value"), State("nc-date", "value"), State("nc-inviter", "value"), State("nc-class", "value"),
          State("nc-care", "value"), State("nc-filter", "value"), prevent_initial_call=True)
def add(n, name, gender, school, phone, parent, d, inviter, cid, care, mode):
    u = auth.current_user()
    if not n or not auth.has(u, "students_edit"):
        raise PreventUpdate
    if not (name or "").strip():
        return ui.note("이름을 입력하세요.", "danger"), no_update
    if cid and cid not in {c["id"] for c in auth.visible_classes(u, auth.current_dept_id(u))}:
        return ui.note("이 학년도의 반만 고를 수 있습니다.", "danger"), no_update
    if not auth.is_full(u) and cid and cid not in auth.my_class_ids(u):
        return ui.note("담당 반에만 배정할 수 있습니다.", "danger"), no_update
    if not auth.is_full(u) and not cid:
        mine = [c["id"] for c in auth.visible_classes(u, auth.current_dept_id(u))]
        cid = mine[0] if mine else ""
    dept = auth.current_dept_id(u)
    s = store.insert("students", {"dept_id": dept, "year": auth.current_year(), "class_id": cid or "", "name": name.strip(), "gender": gender or "",
                                  "school": school or "", "phone": phone or "", "mother_phone": parent or "",
                                  "status": "새친구", "registered_at": d or sv.today().isoformat(),
                                  "consent_privacy": "N", "updated_at": now_str()})
    store.insert("newcomers", {"student_id": s["id"], "dept_id": dept, "first_visit": d or sv.today().isoformat(),
                               "inviter": inviter or "", "stage": "등록", "care_staff_id": care or "",
                               "updated_at": now_str()})
    sv.link_students(dept)
    sv.audit(u, "새친구등록", "students", s["id"], s["name"])
    return ui.note(f"{s['name']} 새친구를 등록했습니다."), _list(u, mode)


@callback(Output("nc-msg", "children", allow_duplicate=True), Input({"type": "nc-stage", "id": ALL}, "value"),
          prevent_initial_call=True)
def stage(values):
    u = auth.current_user()
    t = ctx.triggered_id
    if not t or not auth.has(u, "students_edit") or not ctx.triggered or ctx.triggered[0]["value"] is None:
        raise PreventUpdate
    nc = store.get("newcomers", t["id"])
    val = ctx.triggered[0]["value"]
    if not nc or nc.get("stage") == val:
        raise PreventUpdate
    store.update("newcomers", nc["id"], {"stage": val, "updated_at": now_str()})
    if val in ("정착완료", "반배정완료"):
        s = store.get("students", nc["student_id"])
        if s and s.get("status") == "새친구":
            store.update("students", s["id"], {"status": "재적"})
    sv.audit(u, "새친구 단계변경", "newcomers", nc["id"], val)
    return ui.note(f"단계를 '{val}'(으)로 바꿨습니다." + (" 학생 상태가 '재적'으로 바뀌었습니다." if val in ("정착완료", "반배정완료") else ""))

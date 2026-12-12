import dash
import dash_bootstrap_components as dbc
from dash import ALL, Input, Output, State, callback, ctx, html, no_update
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store
from data.schema import GROUP_KINDS

dash.register_page(__name__, path="/groups", title="임원·예배팀", name="임원·예배팀")


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "groups"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("임원·예배팀", ui.no_dept())
    y = int(auth.current_year())
    years = sorted({g.get("year") for g in store.find("groups", dept_id=dept)} | {str(y)}, reverse=True)
    edit = None
    if auth.has(u, "groups_edit"):
        students = sv.visible_students(u, dept)
        staff = [s for s in store.all("staff") if s.get("active") != "N" and auth.in_year(s)
                 and (not s.get("dept_ids") or dept in s["dept_ids"])]
        people = [{"label": f"(학생) {s['name']}", "value": "s:" + s["id"]} for s in students] + \
                 [{"label": f"(교사) {s['name']}", "value": "t:" + s["id"]} for s in staff]
        edit = dbc.Card(dbc.CardBody([
            html.Div("그룹 만들기", className="fw-bold mb-2"),
            dbc.Row([ui.field("이름", dbc.Input(id="gp-name", placeholder="예: 학생회 임원단, 찬양팀"), md=5, width=12),
                     ui.field("종류", dbc.Select(id="gp-kind", options=ui.list_opts(GROUP_KINDS), value="임원"), md=3, width=6),
                     ui.field("연도", dbc.Input(id="gp-year", value=str(y)), md=2, width=6)]),
            dbc.Button("그룹 추가", id="gp-add", size="sm", color="primary"),
            html.Hr(),
            html.Div("구성원 추가", className="fw-bold mb-2"),
            dbc.Row([ui.field("그룹", dbc.Select(id="gm-group", options=[]), md=4, width=12),
                     ui.field("사람", dbc.Select(id="gm-person", options=people), md=4, width=7),
                     ui.field("역할", dbc.Input(id="gm-pos", placeholder="회장/인도/건반"), md=4, width=5)]),
            dbc.Button("구성원 추가", id="gm-add", size="sm", color="primary"),
        ]), className="mb-3 bg-light")
    else:
        edit = dbc.Select(id="gm-group", options=[], style={"display": "none"})
    return ui.page("임원·예배팀", html.Div(id="gp-msg"),
                   dbc.Select(id="gp-yearsel", options=ui.list_opts(years), value=str(y), className="mb-3",
                              style={"maxWidth": "140px"}),
                   html.Div(id="gp-list"), edit,
                   subtitle="임원 계정은 이 화면과 공유된 자료·일정만 볼 수 있습니다.")


@callback(Output("gp-list", "children"), Output("gm-group", "options"), Input("gp-yearsel", "value"), Input("gp-msg", "children"))
def render(year, _):
    u = auth.current_user()
    if not auth.has(u, "groups"):
        raise PreventUpdate
    dept = auth.current_dept_id(u)
    groups = [g for g in store.find("groups", dept_id=dept) if g.get("year") == year]
    members = store.all("group_members")
    students = {s["id"]: s for s in store.find("students", dept_id=dept)}
    staff = {s["id"]: s for s in store.all("staff")}
    cn = sv.class_name_map()
    can_edit = auth.has(u, "groups_edit")
    cards = []
    for g in groups:
        items = []
        for m in [m for m in members if m["group_id"] == g["id"]]:
            if m.get("student_id"):
                p = students.get(m["student_id"], {})
                sub = cn.get(p.get("class_id"), "")
                phone = p.get("phone") if auth.can_view_student(u, p) else ""
            else:
                p = staff.get(m.get("staff_id"), {})
                sub = "교사"
                phone = p.get("phone") if u["role"] != "officer" else ""
            items.append(html.Div([
                ui.badge(m.get("position") or "-", "primary"), html.Span(p.get("name", "(삭제됨)"), className="fw-bold me-2"),
                html.Span(sub, className="small-muted me-2"), ui.tel(phone),
                dbc.Button("×", id={"type": "gm-del", "id": m["id"]}, size="sm", color="link", className="text-danger ms-auto p-0")
                if can_edit else None], className="d-flex align-items-center mb-1"))
        cards.append(dbc.Card(dbc.CardBody([html.Div([html.B(g["name"]), ui.badge(g.get("kind", ""), "light", "text-dark ms-2")],
                                                     className="mb-2"), *(items or [html.Div("구성원 없음", className="small text-muted")])]),
                              className="mb-2 shadow-sm"))
    return cards or [dbc.Alert("등록된 그룹이 없습니다.", color="light")], ui.opts(groups)


@callback(Output("gp-msg", "children"), Input("gp-add", "n_clicks"), State("gp-name", "value"), State("gp-kind", "value"),
          State("gp-year", "value"), prevent_initial_call=True)
def add_group(n, name, kind, year):
    u = auth.current_user()
    if not n or not auth.has(u, "groups_edit"):
        raise PreventUpdate
    if not (name or "").strip():
        return ui.note("그룹 이름을 입력하세요.", "danger")
    g = store.insert("groups", {"dept_id": auth.current_dept_id(u), "name": name.strip(), "kind": kind, "year": year})
    sv.audit(u, "그룹추가", "groups", g["id"], name)
    return ui.note(f"'{name}' 그룹을 만들었습니다.")


@callback(Output("gp-msg", "children", allow_duplicate=True), Input("gm-add", "n_clicks"), State("gm-group", "value"),
          State("gm-person", "value"), State("gm-pos", "value"), prevent_initial_call=True)
def add_member(n, gid, person, pos):
    u = auth.current_user()
    if not n or not auth.has(u, "groups_edit"):
        raise PreventUpdate
    if not gid or not person:
        return ui.note("그룹과 사람을 선택하세요.", "danger")
    kind, pid = person.split(":", 1)
    store.insert("group_members", {"group_id": gid, "student_id": pid if kind == "s" else "",
                                   "staff_id": pid if kind == "t" else "", "position": pos or ""})
    return ui.note("구성원을 추가했습니다.")


@callback(Output("gp-msg", "children", allow_duplicate=True), Input({"type": "gm-del", "id": ALL}, "n_clicks"),
          prevent_initial_call=True)
def del_member(clicks):
    u = auth.current_user()
    if not any(clicks or []) or not auth.has(u, "groups_edit") or not ctx.triggered_id:
        raise PreventUpdate
    store.delete("group_members", ctx.triggered_id["id"])
    return ui.note("구성원을 뺐습니다.")

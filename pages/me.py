import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, callback, html
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store

dash.register_page(__name__, path="/me", title="내 정보", name="내 정보")


def layout(**_):
    u = auth.current_user()
    if not u:
        return html.Div()
    cn = sv.class_name_map()
    classes = ", ".join(cn.get(c, "") for c in auth.my_class_ids(u)) or "-"
    return ui.page("내 정보", dbc.Card(dbc.CardBody([
        html.Div([html.B(u["name"]), html.Span(f" · {u.get('position', '')} · {auth.ROLES.get(u['role'])}")]),
        html.Div(f"아이디: {u.get('username')}", className="small text-muted"),
        None if u.get("student_id") else html.Div(f"담당 반: {classes}", className="small text-muted"),
        html.Div(f"사역: {u.get('ministry') or '-'}", className="small text-muted"),
    ]), className="mb-3 shadow-sm"), dbc.Card(dbc.CardBody([
        html.Div("비밀번호 변경", className="fw-bold mb-2"),
        ui.field("현재 비밀번호", dbc.Input(id="me-old", type="password"), md=12),
        ui.field("새 비밀번호 (6자 이상)", dbc.Input(id="me-new", type="password"), md=12),
        ui.field("새 비밀번호 확인", dbc.Input(id="me-new2", type="password"), md=12),
        dbc.Button("변경", id="me-save", color="primary", size="sm"), html.Div(id="me-msg", className="mt-2"),
    ]), className="shadow-sm"))


@callback(Output("me-msg", "children"), Input("me-save", "n_clicks"), State("me-old", "value"), State("me-new", "value"),
          State("me-new2", "value"), prevent_initial_call=True)
def change(n, old, new, new2):
    u = auth.current_user()
    if not n or not u:
        raise PreventUpdate
    if not auth.check_pw(u.get("password_hash"), old or ""):
        return ui.note("현재 비밀번호가 틀립니다.", "danger")
    if not new or len(new) < 6:
        return ui.note("새 비밀번호는 6자 이상이어야 합니다.", "danger")
    if new != new2:
        return ui.note("새 비밀번호가 서로 다릅니다.", "danger")
    store.update("staff", u["id"], {"password_hash": auth.hash_pw(new)})
    sv.audit(u, "비밀번호변경", "staff", u["id"])
    return ui.note("비밀번호를 바꿨습니다.")

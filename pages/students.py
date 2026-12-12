import io

import dash
import dash_bootstrap_components as dbc
import pandas as pd
from dash import Input, Output, State, callback, dcc, html
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store
from data.schema import STUDENT_STATUS

dash.register_page(__name__, path="/students", title="학생", name="학생")


def layout(class_id="", **_):
    u = auth.current_user()
    if not auth.has(u, "students"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("학생", ui.no_dept())
    classes = auth.visible_classes(u, dept)
    actions = []
    if auth.has(u, "students_edit"):
        actions.append(dbc.Button([html.I(className="bi bi-person-plus me-1"), "학생 등록"],
                                  href="/students/new", color="primary", size="sm"))
    if auth.class_scope_all(u):
        actions.append(dbc.Button([html.I(className="bi bi-file-earmark-excel me-1"), "엑셀"],
                                  id="stu-export", color="outline-success", size="sm"))
    return ui.page(f"{auth.current_year()}학년도 학생 명단", dbc.Row([
        dbc.Col(dbc.Input(id="stu-q", placeholder="이름·학교·전화 검색", debounce=True), xs=12, md=4),
        dbc.Col(dbc.Select(id="stu-class", options=ui.opts(classes, empty="전체 반") + [{"label": "반 미배정", "value": "_none"}],
                           value=class_id or ""), xs=6, md=4),
        dbc.Col(dbc.Select(id="stu-status", options=[{"label": "재적+새친구", "value": ""}] + ui.list_opts(STUDENT_STATUS)
                           + [{"label": "전체", "value": "all"}], value=""), xs=6, md=4),
    ], className="g-2 mb-3"), html.Div(id="stu-count", className="small text-muted mb-2"),
        html.Div(id="stu-list"), dcc.Download(id="stu-dl"), actions=actions)


@callback(Output("stu-list", "children"), Output("stu-count", "children"),
          Input("stu-q", "value"), Input("stu-class", "value"), Input("stu-status", "value"))
def render(q, cid, status):
    u = auth.current_user()
    dept = auth.current_dept_id(u)
    rows = sv.visible_students(u, dept, include_left=True)
    if cid == "_none":
        rows = [s for s in rows if not s.get("class_id")]
    elif cid:
        rows = [s for s in rows if s.get("class_id") == cid]
    if status == "all":
        pass
    elif status:
        rows = [s for s in rows if s.get("status") == status]
    else:
        rows = [s for s in rows if s.get("status") in ("재적", "새친구", "")]
    if q:
        q = q.strip()
        rows = [s for s in rows if q in s["name"] or q in s.get("school", "") or q in s.get("phone", "")
                or q in s.get("mother_name", "") or q in s.get("father_name", "")]
    cn = sv.class_name_map()
    items = []
    for s in rows:
        badges = []
        if s.get("status") and s["status"] != "재적":
            badges.append(ui.badge(s["status"], "info" if s["status"] == "새친구" else "secondary"))
        items.append(html.Div([
            html.A(ui.avatar(s.get("photo_file_id")), href=f"/students/{s['id']}"),
            html.A(html.Div([html.Div([html.Span(s["name"], className="fw-bold me-2"), *badges]),
                             html.Div(f"{cn.get(s.get('class_id'), '반 미배정')} · {s.get('school', '')} {s.get('grade', '')}",
                                      className="small-muted")]), href=f"/students/{s['id']}", className="flex-grow-1"),
            ui.tel(s.get("phone")),
        ], className="student-row"))
    return items or [dbc.Alert("학생이 없습니다.", color="light")], f"{len(rows)}명"


EXPORT_COLS = {"name": "이름", "class": "반", "gender": "성별", "birth": "생년월일", "phone": "전화번호",
               "school": "학교", "grade": "학년", "father_name": "아버지", "father_phone": "아버지 연락처",
               "mother_name": "어머니", "mother_phone": "어머니 연락처", "address": "주소", "baptism": "세례",
               "status": "상태", "consent_privacy": "개인정보동의", "consent_photo": "사진동의",
               "registered_at": "등록일", "note": "참고사항"}


@callback(Output("stu-dl", "data"), Input("stu-export", "n_clicks"), prevent_initial_call=True)
def export(n):
    u = auth.current_user()
    if not n or not auth.class_scope_all(u):
        raise PreventUpdate
    dept = auth.current_dept_id(u)
    cn = sv.class_name_map()
    rows = []
    for s in sv.visible_students(u, dept, include_left=True):
        r = {k: s.get(k, "") for k in EXPORT_COLS}
        r["class"] = cn.get(s.get("class_id"), "")
        rows.append(r)
    df = pd.DataFrame(rows, columns=list(EXPORT_COLS)).rename(columns=EXPORT_COLS)
    sv.audit(u, "학생명단 내보내기", "students", "", f"{auth.current_year()}학년도 {len(rows)}명")
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return dcc.send_bytes(buf.getvalue(), f"학생명단_{auth.current_year()}학년도_{sv.today().isoformat()}.xlsx")

import dash
import dash_bootstrap_components as dbc
from dash import ALL, Input, Output, State, callback, dcc, html, no_update
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store

dash.register_page(__name__, path="/classes", title="부서·반 관리", name="부서·반")


def _section(title, *children, desc=None):
    return dbc.Card(dbc.CardBody([html.Div(title, className="fw-bold"),
                                  html.Div(desc, className="small text-muted mb-2") if desc else None, *children]),
                    className="mb-3 shadow-sm")


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "classes_manage"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("부서·반 관리", _dept_section(u), ui.no_dept())
    year = auth.current_year()
    years = auth.year_options()
    src_default = next((y for y in years if y < year), years[-1] if years else year)
    return ui.page(f"{year}학년도 부서·반 관리",
                   html.Div(id="cl-msg"),
                   _section(f"{year}학년도 반 목록", html.Div(id="cl-table"),
                            desc="반·학생·교사 배정은 학년도마다 따로 관리합니다. 다른 학년도는 상단의 학년도 메뉴에서 고르세요."),
                   _section("새 학년도 시작 (지난 학년도에서 가져오기)", dbc.Row([
                       ui.field("가져올 학년도", dbc.Select(id="ny-src", options=ui.list_opts(years), value=src_default), md=3, width=6),
                       ui.field("새 학년도", dbc.Input(id="ny-dst", type="number", value=str(int(year) + 1)), md=3, width=6),
                   ]), dbc.Checkbox(id="ny-promote", value=True,
                                    label="학년 올리기 (중1→중2 … 중3→고1, 고3은 지난 학년도에서 졸업 처리)"),
                       dbc.Checkbox(id="ny-staff", value=True, label="교사 명단과 반 담당도 이어가기 (같은 이름의 반)"),
                       dcc.ConfirmDialogProvider(dbc.Button("새 학년도 만들기", color="success", size="sm", className="mt-2"),
                                                 id="ny-go", message="지난 학년도의 반·학생·교사 명단을 새 학년도로 가져옵니다. 진행할까요?"),
                       html.Div(id="ny-msg", className="mt-2"),
                       desc="반은 같은 이름으로 새로 만들고, 학생 정보는 새 학년도용으로 복사합니다. 지난 학년도의 출석·심방 기록은 "
                            "그대로 남습니다. 여러 번 눌러도 이미 가져온 학생은 다시 만들지 않습니다."),
                   _section("반 추가·수정", dbc.Row([
                       ui.field("수정할 반", dbc.Select(id="cl-edit-id", options=[], value=""), md=4, width=12),
                       ui.field("반 이름 *", dbc.Input(id="cl-name", placeholder="예: 중1 남자반"), md=4, width=12),
                       ui.field("학년", dbc.Input(id="cl-grade", placeholder="예: 중1"), md=2, width=4),
                       ui.field("성별", dbc.Select(id="cl-gender", options=ui.list_opts(["", "남", "여", "혼성"])), md=2, width=4),
                       ui.field("순서", dbc.Input(id="cl-sort", type="number"), md=2, width=4),
                       ui.field("사용", dbc.Select(id="cl-active", options=[{"label": "사용", "value": "Y"},
                                                                          {"label": "사용 안 함", "value": "N"}], value="Y"), md=2, width=4),
                   ]), dbc.Button("저장", id="cl-save", color="primary", size="sm"),
                       desc="'수정할 반'을 비워두면 새 반이 추가됩니다."),
                   _section("반 합치기", dbc.Row([
                       ui.field("합쳐질 반 (없어짐)", dbc.Select(id="mg-src", options=[]), md=5, width=6),
                       ui.field("합칠 대상 반", dbc.Select(id="mg-dst", options=[]), md=5, width=6),
                   ]), dbc.Checkbox(id="mg-att", value=True, label="과거 출석 기록도 대상 반으로 옮기기 (반별 통계가 함께 바뀜)"),
                       dcc.ConfirmDialogProvider(dbc.Button("합치기", color="warning", size="sm", className="mt-2"),
                                                 id="mg-go", message="반을 합칠까요? 학생 정보와 담당교사 배정이 함께 이동합니다."),
                       desc="학생 정보·담당교사가 함께 이동하고, 반 이동 이력이 남습니다."),
                   _section("반 나누기 / 학생 이동", dbc.Row([
                       ui.field("원래 반", dbc.Select(id="sp-src", options=[]), md=4, width=12),
                       ui.field("이동할 반 (기존)", dbc.Select(id="sp-dst", options=[]), md=4, width=6),
                       ui.field("또는 새 반 이름", dbc.Input(id="sp-new", placeholder="새 반을 만들어 이동"), md=4, width=6),
                   ]), dbc.Checklist(id="sp-students", options=[], value=[], className="mb-2"),
                       dbc.Checkbox(id="sp-att", value=True, label="이동하는 학생의 과거 출석 기록도 함께 옮기기"),
                       dbc.Button("선택 학생 이동", id="sp-go", color="primary", size="sm", className="mt-2"),
                       desc="원래 반을 고른 뒤 옮길 학생을 체크하세요."),
                   _section("연간 일괄 진급", html.Div(id="pr-table"),
                            dbc.Checkbox(id="pr-att", value=False, label="과거 출석 기록도 새 반으로 옮기기 (보통은 체크하지 않음: 작년 기록은 작년 반 기준 유지)"),
                            dcc.ConfirmDialogProvider(dbc.Button("일괄 진급 실행", color="danger", size="sm", className="mt-2"),
                                                      id="pr-go", message="모든 반의 학생을 지정한 반으로 한 번에 옮깁니다. 진행할까요?"),
                            desc="예) 중1 남자반 → 중2 남자반, 고3 → 졸업 또는 청년부 반. 비워두면 그대로 둡니다. "
                                 "반 이름을 그대로 쓰고 담당교사만 바꾸는 방식이라면 진급 대신 교사 배정을 바꾸세요."),
                   _dept_section(u))


def _dept_section(u):
    return _section("부서 관리", html.Div(id="dp-list"), dbc.Row([
        ui.field("수정할 부서", dbc.Select(id="dp-id", options=[], value=""), md=4, width=12),
        ui.field("부서 이름", dbc.Input(id="dp-name", placeholder="예: 청년부"), md=4, width=6),
        ui.field("순서", dbc.Input(id="dp-sort", type="number"), md=2, width=3),
        ui.field("사용", dbc.Select(id="dp-active", options=[{"label": "사용", "value": "Y"}, {"label": "중지", "value": "N"}],
                                  value="Y"), md=2, width=3),
    ]), dbc.Button("부서 저장", id="dp-save", color="primary", size="sm"), html.Div(id="dp-msg", className="mt-2"),
        desc="부서는 청소년부·어린이부·청년부처럼 나누며, 상단 메뉴에서 부서를 바꿔 관리합니다.")


def _all_classes(dept, include_inactive=False):
    return auth.year_classes(dept, include_inactive=include_inactive)


@callback(Output("cl-table", "children"), Output("cl-edit-id", "options"), Output("mg-src", "options"),
          Output("mg-dst", "options"), Output("sp-src", "options"), Output("sp-dst", "options"), Output("pr-table", "children"),
          Input("cl-msg", "children"))
def refresh(_):
    u = auth.current_user()
    if not auth.has(u, "classes_manage"):
        raise PreventUpdate
    dept = auth.current_dept_id(u)
    classes = _all_classes(dept, True)
    active = [c for c in classes if c.get("active") != "N"]
    students = [s for s in sv.year_students(dept) if s.get("status") not in ("졸업", "이동")]
    rows = []
    for c in classes:
        n = len([s for s in students if s.get("class_id") == c["id"]])
        t = ", ".join(x["name"] for x in sv.class_teachers(c["id"]))
        state = "" if c.get("active") != "N" else ui.badge("사용 안 함", "secondary")
        rows.append([html.A(c["name"], href=f"/students?class_id={c['id']}"), c.get("grade", ""), n, t or "-", state])
    unassigned = len([s for s in students if not s.get("class_id")])
    if unassigned:
        rows.append([html.A("반 미배정", href="/students?class_id=_none"), "", unassigned, "", ""])
    edit_opts = [{"label": "(새 반 추가)", "value": ""}] + ui.opts(classes)
    o = ui.opts(active, empty="선택")
    # 진급 대상: 같은 학년도 모든 부서의 활성 반 + 졸업
    all_active = []
    dn = {d["id"]: d["name"] for d in store.all("departments")}
    year = auth.current_year()
    for c in store.all("classes"):
        if c.get("active") != "N" and c.get("year") == year:
            all_active.append({"label": (c["name"] if c["dept_id"] == dept else f"[{dn.get(c['dept_id'], '')}] {c['name']}"),
                               "value": c["id"]})
    target_opts = [{"label": "그대로", "value": ""}, {"label": "졸업 처리", "value": "GRADUATE"}] + all_active
    pr = [dbc.Row([dbc.Col(c["name"], xs=5, className="pt-1"),
                   dbc.Col(dbc.Select(id={"type": "pr-to", "cid": c["id"]}, options=target_opts, value="", size="sm"), xs=7)],
                  className="mb-1") for c in active]
    sp_dst = [{"label": "선택 안 함", "value": ""}] + [x for x in all_active]
    return (ui.table(["반", "학년", "학생 수", "담당교사", ""], rows), edit_opts, o, o, o, sp_dst, pr)


@callback(Output("cl-name", "value"), Output("cl-grade", "value"), Output("cl-gender", "value"), Output("cl-sort", "value"),
          Output("cl-active", "value"), Input("cl-edit-id", "value"), prevent_initial_call=True)
def fill(cid):
    c = store.get("classes", cid) if cid else None
    if not c:
        return "", "", "", "", "Y"
    return c["name"], c.get("grade", ""), c.get("gender", ""), c.get("sort", ""), c.get("active") or "Y"


@callback(Output("cl-msg", "children"), Input("cl-save", "n_clicks"), State("cl-edit-id", "value"), State("cl-name", "value"),
          State("cl-grade", "value"), State("cl-gender", "value"), State("cl-sort", "value"), State("cl-active", "value"),
          prevent_initial_call=True)
def save_class(n, cid, name, grade, gender, sort, active):
    u = auth.current_user()
    if not n or not auth.has(u, "classes_manage"):
        raise PreventUpdate
    if not (name or "").strip():
        return ui.note("반 이름을 입력하세요.", "danger")
    dept = auth.current_dept_id(u)
    data = {"name": name.strip(), "grade": grade or "", "gender": gender or "", "sort": sort or "0", "active": active or "Y"}
    if cid:
        store.update("classes", cid, data)
        sv.audit(u, "반수정", "classes", cid, name)
        return ui.note(f"'{name}' 반을 수정했습니다.")
    if not sort:
        data["sort"] = str(len(_all_classes(dept, True)) + 1)
    c = store.insert("classes", {**data, "dept_id": dept, "year": auth.current_year()})
    sv.audit(u, "반추가", "classes", c["id"], name)
    return ui.note(f"'{name}' 반을 추가했습니다.")


@callback(Output("cl-msg", "children", allow_duplicate=True), Input("mg-go", "submit_n_clicks"), State("mg-src", "value"),
          State("mg-dst", "value"), State("mg-att", "value"), prevent_initial_call=True)
def merge(n, src, dst, move_att):
    u = auth.current_user()
    if not n or not auth.has(u, "classes_manage"):
        raise PreventUpdate
    if not src or not dst or src == dst:
        return ui.note("서로 다른 두 반을 선택하세요.", "danger")
    cnt = sv.merge_classes(u, src, dst, bool(move_att))
    return ui.note(f"반을 합쳤습니다. 학생 {cnt}명이 이동했습니다.")


@callback(Output("sp-students", "options"), Output("sp-students", "value"), Input("sp-src", "value"))
def split_students(src):
    if not src:
        return [], []
    rows = sorted([s for s in store.find("students", class_id=src) if s.get("status") not in ("졸업", "이동")],
                  key=lambda s: s["name"])
    return [{"label": s["name"], "value": s["id"]} for s in rows], []


@callback(Output("cl-msg", "children", allow_duplicate=True), Input("sp-go", "n_clicks"), State("sp-src", "value"),
          State("sp-dst", "value"), State("sp-new", "value"), State("sp-students", "value"), State("sp-att", "value"),
          prevent_initial_call=True)
def split(n, src, dst, new_name, ids, move_att):
    u = auth.current_user()
    if not n or not auth.has(u, "classes_manage"):
        raise PreventUpdate
    if not ids:
        return ui.note("이동할 학생을 선택하세요.", "danger")
    if (new_name or "").strip():
        src_c = store.get("classes", src)
        c = store.insert("classes", {"dept_id": src_c["dept_id"], "year": src_c.get("year", ""), "name": new_name.strip(), "grade": src_c.get("grade", ""),
                                     "gender": src_c.get("gender", ""), "sort": str(sv.to_int(src_c.get("sort")) + 1),
                                     "active": "Y"})
        dst = c["id"]
    if not dst or dst == src:
        return ui.note("이동할 반을 선택하거나 새 반 이름을 입력하세요.", "danger")
    cnt = sv.move_students(u, ids, dst, "반 나누기/이동", bool(move_att))
    return ui.note(f"학생 {cnt}명을 '{store.get('classes', dst)['name']}'(으)로 옮겼습니다.")


@callback(Output("cl-msg", "children", allow_duplicate=True), Input("pr-go", "submit_n_clicks"),
          State({"type": "pr-to", "cid": ALL}, "value"), State({"type": "pr-to", "cid": ALL}, "id"), State("pr-att", "value"),
          prevent_initial_call=True)
def promote(n, values, ids, move_att):
    u = auth.current_user()
    if not n or not auth.has(u, "classes_manage"):
        raise PreventUpdate
    mapping = {i["cid"]: v for i, v in zip(ids, values) if v and v != i["cid"]}
    if not mapping:
        return ui.note("진급할 대상 반을 하나 이상 지정하세요.", "warning")
    cnt = sv.promote(u, mapping, bool(move_att))
    return ui.note(f"일괄 진급을 마쳤습니다. 학생 {cnt}명 처리.")


@callback(Output("ny-msg", "children"), Input("ny-go", "submit_n_clicks"), State("ny-src", "value"),
          State("ny-dst", "value"), State("ny-promote", "value"), State("ny-staff", "value"), prevent_initial_call=True)
def new_year(n, src, dst, promote, carry):
    u = auth.current_user()
    if not n or not auth.has(u, "classes_manage"):
        raise PreventUpdate
    dst = str(dst or "").strip()
    if not auth.valid_year(src) or not auth.valid_year(dst) or src == dst:
        return ui.note("서로 다른 두 학년도를 고르세요.", "danger")
    dept = auth.current_dept_id(u)
    if not auth.year_classes(dept, src, include_inactive=False):
        return ui.note(f"{src}학년도에 가져올 반이 없습니다.", "warning")
    r = sv.start_year(u, dept, src, dst, bool(promote), bool(carry))
    return ui.note([f"{dst}학년도를 만들었습니다: 새 반 {r['classes']}개, 학생 {r['students']}명, "
                    f"졸업 처리 {r['graduated']}명, 교사 {r['staff']}명. ",
                    html.A(f"{dst}학년도로 이동", href=f"/year/{dst}?next=/classes")], duration=30000)


# ------------------------------------------------ 부서
@callback(Output("dp-list", "children"), Output("dp-id", "options"), Input("dp-msg", "children"))
def dept_list(_):
    u = auth.current_user()
    if not auth.has(u, "classes_manage"):
        raise PreventUpdate
    depts = sorted(store.all("departments"), key=lambda d: (sv.to_int(d.get("sort")), d["name"]))
    if u.get("dept_ids"):
        depts = [d for d in depts if d["id"] in u["dept_ids"].split(",")]
    badges = [ui.badge(d["name"] + ("" if d.get("active") != "N" else " (중지)"), "primary" if d.get("active") != "N" else "secondary")
              for d in depts]
    opts = [{"label": "(새 부서 추가)", "value": ""}] + ui.opts(depts)
    return html.Div(badges, className="mb-2"), opts


@callback(Output("dp-name", "value"), Output("dp-sort", "value"), Output("dp-active", "value"), Input("dp-id", "value"),
          prevent_initial_call=True)
def dept_fill(did):
    d = store.get("departments", did) if did else None
    return (d["name"], d.get("sort", ""), d.get("active") or "Y") if d else ("", "", "Y")


@callback(Output("dp-msg", "children"), Input("dp-save", "n_clicks"), State("dp-id", "value"), State("dp-name", "value"),
          State("dp-sort", "value"), State("dp-active", "value"), prevent_initial_call=True)
def dept_save(n, did, name, sort, active):
    u = auth.current_user()
    if not n or not auth.has(u, "classes_manage"):
        raise PreventUpdate
    if not (name or "").strip():
        return ui.note("부서 이름을 입력하세요.", "danger")
    if did:
        store.update("departments", did, {"name": name.strip(), "sort": sort or "0", "active": active or "Y"})
        sv.audit(u, "부서수정", "departments", did, name)
        return ui.note("부서를 수정했습니다.")
    if u.get("dept_ids"):
        return ui.note("새 부서는 전체 부서 권한을 가진 관리자만 추가할 수 있습니다.", "danger")
    d = store.insert("departments", {"name": name.strip(), "sort": sort or str(len(store.all("departments")) + 1),
                                     "active": "Y"})
    sv.audit(u, "부서추가", "departments", d["id"], name)
    return ui.note(f"'{name}' 부서를 추가했습니다. 상단 메뉴에서 부서를 바꿔 반을 만드세요.")

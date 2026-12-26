import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, callback, html, no_update
from dash.exceptions import PreventUpdate

import auth
import config
import services as sv
import ui
from data import store

dash.register_page(__name__, path="/staff", title="교사 관리", name="교사")


def _visible_staff(u, dept, year=None):
    rows = [s for s in store.all("staff") if auth.in_year(s, year)
            and (not s.get("dept_ids") or dept in s["dept_ids"].split(","))]
    return sorted(rows, key=lambda s: (list(auth.ROLES).index(s["role"]) if s.get("role") in auth.ROLES else 9, s["name"]))


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "staff_view"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("교사 관리", ui.no_dept())
    editable = auth.has(u, "staff_manage")
    depts = [store.get("departments", d) for d in auth.allowed_dept_ids(u)]
    form = None
    if editable:
        roles = [{"label": v, "value": k} for k, v in auth.ROLES.items() ]
        form = dbc.Card(dbc.CardBody([
            html.Div("교사·교역자·임원 등록/수정", className="fw-bold mb-2"),
            dbc.Row([
                ui.field("수정할 사람", dbc.Select(id="sf-id", options=[], value=""), md=4),
                ui.field("이름 *", dbc.Input(id="sf-name"), md=4, width=6),
                ui.field("직분", dbc.Input(id="sf-position", placeholder="전도사/집사/교사/학생회장"), md=4, width=6),
                ui.field("전화번호", dbc.Input(id="sf-phone", type="tel"), md=4, width=6),
                ui.field("이메일", dbc.Input(id="sf-email", type="email"), md=4, width=6),
                ui.field("생년월일", dbc.Input(id="sf-birth", type="date"), md=4, width=6),
                ui.field("주소", dbc.Input(id="sf-address"), md=8),
                ui.field("사역 (담임·찬양팀·회계 등)", dbc.Input(id="sf-ministry"), md=12),
                ui.field("권한", dbc.Select(id="sf-role", options=roles, value="teacher"), md=4, width=6),
                ui.field("사용", dbc.Select(id="sf-active", options=[{"label": "사용", "value": "Y"},
                                                                  {"label": "중지(권한 회수)", "value": "N"}], value="Y"), md=4, width=6),
                ui.field("소속 부서 (비우면 전체 – 관리자용)", dbc.Checklist(id="sf-depts", options=ui.opts(depts), value=[dept],
                                                                  inline=True), md=12),
                ui.field(f"담당 반 ({auth.current_year()}학년도 · 현재 부서)", dbc.Checklist(id="sf-classes", options=ui.opts(auth.visible_classes(u, dept)),
                                                          value=[], inline=True), md=12),
                ui.field("로그인 아이디 (비우면 전화번호)", dbc.Input(id="sf-username", autoComplete="off"), md=4, width=6),
                ui.field(f"비밀번호 (새로 정할 때만 · 처음엔 {config.INITIAL_PASSWORD})",
                         dbc.Input(id="sf-password", type="password", autoComplete="new-password"), md=4, width=6),
                ui.field("메모", dbc.Input(id="sf-note"), md=4),
            ]),
            dbc.Button("저장", id="sf-save", color="primary", size="sm"), html.Div(id="sf-msg", className="mt-2"),
        ]), className="mb-3 bg-light")
    else:
        form = dbc.Select(id="sf-id", options=[], style={"display": "none"})
    return ui.page(f"{auth.current_year()}학년도 교사·교역자", form, html.Div(id="sf-list"),
                   subtitle="사역을 그만둔 분은 '중지'로 바꾸면 즉시 로그인·열람 권한이 회수됩니다. "
                            "임원팀·예배팀 학생 계정은 각 팀의 '구성원' 탭에서 만듭니다.")


@callback(Output("sf-list", "children"), Output("sf-id", "options"), Input("sf-msg", "children"))
def render(_):
    u = auth.current_user()
    if not auth.has(u, "staff_view"):
        raise PreventUpdate
    dept = auth.current_dept_id(u)
    cn = sv.class_name_map()
    rows = []
    staff = _visible_staff(u, dept)
    for s in staff:
        classes = ", ".join(cn.get(c, "") for c in (s.get("class_ids") or "").split(",") if c)
        rows.append([html.Span([s["name"], ui.badge("중지", "secondary", "ms-1") if s.get("active") == "N" else None]),
                     [s.get("position", ""), ui.badge("학생", "info", "ms-1") if s.get("student_id") else None], auth.ROLES.get(s.get("role"), s.get("role")), classes, s.get("ministry", ""),
                     ui.tel(s.get("phone"))])
    opts = [{"label": "(새로 등록)", "value": ""}] + [{"label": f"{s['name']} ({s.get('username') or '-'})", "value": s["id"]}
                                                    for s in staff]
    return ui.table(["이름", "직분", "권한", "담당 반", "사역", "연락처"], rows), opts


FIELDS = ["name", "position", "phone", "email", "birth", "address", "ministry", "role", "active", "username", "note"]


@callback(*[Output(f"sf-{k}", "value") for k in FIELDS], Output("sf-depts", "value"), Output("sf-classes", "value"),
          Output("sf-password", "value"), Input("sf-id", "value"), prevent_initial_call=True)
def fill(sid):
    u = auth.current_user()
    s = store.get("staff", sid) if sid else None
    dept = auth.current_dept_id(u)
    if not s:
        return [""] * 7 + ["teacher", "Y", "", "", [dept], [], ""]
    return [s.get(k, "") for k in FIELDS] + [[d for d in (s.get("dept_ids") or "").split(",") if d],
                                             [c for c in (s.get("class_ids") or "").split(",") if c], ""]


@callback(Output("sf-msg", "children"), Input("sf-save", "n_clicks"), State("sf-id", "value"),
          *[State(f"sf-{k}", "value") for k in FIELDS], State("sf-depts", "value"), State("sf-classes", "value"),
          State("sf-password", "value"), prevent_initial_call=True)
def save(n, sid, *vals):
    u = auth.current_user()
    if not n or not auth.has(u, "staff_manage"):
        raise PreventUpdate
    v = dict(zip(FIELDS + ["depts", "classes", "password"], vals))
    if not (v["name"] or "").strip():
        return ui.note("이름을 입력하세요.", "danger")
    old = store.get("staff", sid) if sid else {}
    # 아이디를 비워두면 전화번호 숫자를 아이디로 (다른 교사들과 같은 방식)
    username = (v["username"] or "").strip() or sv.digits(v["phone"])
    if username and any(s.get("username") == username and s["id"] != sid for s in store.all("staff")):
        return ui.note(f"이미 사용 중인 아이디입니다: {username}", "danger")
    dept = auth.current_dept_id(u)
    # 다른 부서·다른 학년도 반 배정은 유지하고 현재 부서·학년도 반만 교체
    cur_classes = {c["id"] for c in auth.year_classes(dept)}
    keep = [c for c in (old.get("class_ids") or "").split(",") if c and c not in cur_classes]
    data = {k: (v[k] or "").strip() if isinstance(v[k], str) else v[k] for k in FIELDS}
    data["username"] = username
    data["note"] = data["note"].replace(sv.AUTO_STOP, "").strip()  # 여기서 저장하면 직접 정한 상태로 봄
    allowed = set(auth.allowed_dept_ids(u))
    depts = [d for d in (v["depts"] or []) if d in allowed]
    if u.get("dept_ids"):  # 부서 제한 관리자는 전체 부서 계정을 만들 수 없음
        depts = depts or [dept]
    data["dept_ids"] = ",".join(depts)
    data["class_ids"] = ",".join(keep + [c for c in (v["classes"] or []) if c in cur_classes])
    # 학년도는 상단 메뉴에서 고른 학년도를 따름: 이 학년도 교사 명단에 넣고 다른 학년도는 그대로 둠
    ys = auth.staff_years(old) if old else []
    if old and not ys:
        data["years"] = ""  # 모든 학년도 (관리자 등) 그대로
    else:
        data["years"] = ",".join(sorted(set(ys) | {auth.current_year()}))
    if v["password"]:
        if len(v["password"]) < 4:
            return ui.note("비밀번호는 4자 이상으로 정하세요.", "danger")
        data["password_hash"] = auth.hash_pw(v["password"])
    login_msg = ""
    if username and not v["password"] and not old.get("password_hash"):
        data["password_hash"] = auth.hash_pw(config.INITIAL_PASSWORD)
        login_msg = f" 로그인: 아이디 {username} / 처음 비밀번호 {config.INITIAL_PASSWORD}"
    elif not username:
        login_msg = " (전화번호나 아이디가 없어 아직 로그인할 수 없습니다)"
    if sid:
        store.update("staff", sid, data)
        if old.get("student_id"):  # 학생 계정이면 학생 기록에도 같은 정보로
            sv.update_student(old["student_id"], {k: data[k] for k in ("name", "phone", "birth", "address")})
        sv.audit(u, "교사수정", "staff", sid, data["name"] + (" (비밀번호 변경)" if v["password"] else ""))
        return ui.note(f"{data['name']} 정보를 저장했습니다." + login_msg, duration=15000 if login_msg else 4000)
    s = store.insert("staff", data)
    sv.audit(u, "교사등록", "staff", s["id"], data["name"])
    return ui.note(f"{data['name']}님을 등록했습니다." + login_msg, duration=15000 if login_msg else 4000)

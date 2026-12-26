"""임원팀(/officers)·예배팀(/worship) 화면의 공통 부분: 모임 계획·결과, 자료(QT·악보), 출석, 구성원.

두 화면은 그룹 종류(groups.kind)로 나뉘고, 콜백은 선택된 그룹 id 로 권한을 다시 확인합니다.
"""
import dash_bootstrap_components as dbc
from dash import ALL, Input, Output, State, callback, clientside_callback, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate

import auth
import config
import services as sv
import ui
from data import store
from data.schema import ATTENDANCE_STATUS, GROUP_KINDS, PRESENT_STATUS, TEAM_FILE_CATEGORIES

TITLE = {"officers": "임원팀", "worship": "예배팀"}
SUBTITLE = {"officers": "모임 계획과 결과를 공유하고 모임 출석을 체크합니다.",
            "worship": "매주 QT·악보를 공유하고 출석을 체크합니다."}
MAX_TEXT = 45000  # 구글 시트 한 칸 한도(50,000자) 안쪽
TEXTS = ["title", "place", "qt", "songs", "plan", "result"]
LABELS = {
    "officers": {"title": "모임 제목", "place": "시간·장소", "plan": "모임 계획 (안건)", "result": "모임 결과 (결정사항·할 일)"},
    "worship": {"title": "모임 제목", "place": "시간·장소", "qt": "QT (본문·묵상·나눔)", "songs": "찬양 콘티 (곡 순서·키)",
                "plan": "모임 계획·공지", "result": "모임 결과·기도제목"},
}
ROWS = {"qt": 5, "songs": 4, "plan": 4, "result": 4}


def _groups(team, dept):
    y = auth.current_year()
    rows = [g for g in store.find("groups", dept_id=dept, year=y) if auth.group_team(g) == team]
    return sorted(rows, key=lambda g: g.get("created_at", ""))


def _default_date(gid):
    """다가오는 모임이 있으면 그날, 없으면 최근 예배일"""
    t = sv.today().isoformat()
    coming = [d for d in sv.team_dates(gid) if d >= t]
    return min(coming) if coming else sv.default_date(auth.current_year())


def layout(team, gid=None, date=None):
    u = auth.current_user()
    if not auth.has(u, team):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page(TITLE[team], ui.no_dept())
    groups = _groups(team, dept)
    manage = auth.has(u, "groups_edit")
    subtitle = f"{auth.current_year()}학년도 · {SUBTITLE[team]}"
    if not groups:
        return ui.page(TITLE[team], html.Div(id="gp-msg"),
                       dbc.Alert(f"{auth.current_year()}학년도에 등록된 {TITLE[team]}이 없습니다. " +
                                 ("아래에서 지난 학년도 팀을 가져오거나 새 팀을 만들어주세요." if manage else "전도사님이나 부장집사님께 등록을 요청하세요."),
                                 color="info"),
                       _group_form(team, None) if manage else None, subtitle=subtitle)
    g = next((x for x in groups if x["id"] == gid), groups[0])
    d = date if sv.parse_date(date) else _default_date(g["id"])
    tabs = [dbc.Tab(html.Div([html.Div(id="gp-msg"), html.Div(id="gp-list"),
                              _member_form(g, manage, auth.can_manage_members(u, g)) if auth.can_add_members(u, g) else None,
                              _group_form(team, g) if manage else None], className="pt-3"),
                    label="구성원", tab_id="members"),
            dbc.Tab(html.Div(_meeting_tab(team, u, g, d), className="pt-3"), label="모임·출석", tab_id="meeting"),
            dbc.Tab(html.Div(id="tm-history", className="pt-3"), label="모임 목록", tab_id="history")]
    # 메뉴로 들어오면 구성원부터, 모임 목록의 '열기'(날짜 지정)로 들어오면 그 모임을 보여줌
    active = "meeting" if sv.parse_date(date) else "members"
    return ui.page(TITLE[team],
                   dcc.Store(id="tm-team", data=team), dcc.Store(id="tm-changed", data=0),
                   dcc.Store(id="tm-deleted", data=0),
                   html.Div(dbc.Select(id="tm-group", options=ui.opts(groups), value=g["id"], className="mb-3"),
                            style=None if len(groups) > 1 else {"display": "none"}),
                   dbc.Tabs(tabs, active_tab=active), subtitle=subtitle)


def _meeting_tab(team, u, g, d):
    edit = auth.can_run_group(u, g)
    hide = {} if edit else {"display": "none"}
    fields = []
    for k in TEXTS:
        label = LABELS[team].get(k)
        if not label:  # 이 팀에서 쓰지 않는 항목도 콜백용으로 숨겨 둠
            fields.append(html.Div(dbc.Textarea(id=f"tm-{k}"), style={"display": "none"}))
        elif k in ROWS:
            fields.append(ui.field(label, dbc.Textarea(id=f"tm-{k}", rows=ROWS[k]), md=12))
        else:
            fields.append(ui.field(label, dbc.Input(id=f"tm-{k}"), md=6))
    limit = f"최대 {config.MAX_UPLOAD_MB}MB"
    return [
        dbc.Row([ui.field("모임 날짜", dbc.Input(id="tm-date", type="date", value=d), md=4)]),
        html.Div(id="tm-msg"),
        dbc.Card(dbc.CardBody([
            html.Div(id="tm-view"),
            html.Div([
                dbc.Row(fields),
                html.Div([dbc.Button([html.I(className="bi bi-save me-1"), "모임 내용 저장"], id="tm-save", color="primary"),
                          dcc.ConfirmDialogProvider(dbc.Button("이 날짜 모임 삭제", color="link", className="text-danger"),
                                                    id="tm-del",
                                                    message="이 날짜의 모임 내용·자료·출석을 모두 삭제할까요?")],
                         className="d-flex justify-content-between")], style=hide),
        ]), className="mb-3 shadow-sm"),
        dbc.Card(dbc.CardBody([
            html.Div("QT·악보 자료" if team == "worship" else "모임 자료", className="fw-bold mb-2"),
            html.Div(id="tm-files"),
            html.Div([
                html.Hr(),
                dbc.Row([ui.field("분류", dbc.Select(id="tf-cat", options=ui.list_opts(TEAM_FILE_CATEGORIES[team]),
                                                   value=TEAM_FILE_CATEGORIES[team][0]), md=4, width=5),
                         ui.field("제목 (비우면 파일 이름)", dbc.Input(id="tf-title"), md=8, width=7)]),
                ui.upload("tf-file", f"파일 선택 (PDF·사진·한글 등, {limit})"),
                dcc.Store(id="tf-limit", data=config.MAX_UPLOAD_MB),
                html.Div(id="tf-fname", className="small text-muted mt-1"),
                dbc.Button([html.I(className="bi bi-upload me-1"), "올리기"], id="tf-add", size="sm", color="primary",
                           className="mt-2", disabled=True),
                html.Div(id="tf-msg", className="mt-2"),
            ], style=hide),
        ]), className="mb-3 shadow-sm"),
        html.Div([html.Span("출석체크", className="fw-bold"),
                  dbc.Button("모두 출석", id="ta-all", color="outline-success", size="sm", style=hide)],
                 className="d-flex justify-content-between align-items-center mb-2"),
        html.Div(id="ta-summary", className="mb-2"), html.Div(id="ta-list"), html.Div(id="ta-msg"),
        dbc.Button([html.I(className="bi bi-save me-1"), "출석 저장"], id="ta-save", color="primary",
                   className="w-100 mt-2 mb-3", style=hide),
    ]


def _candidates(g):
    """이 팀에 넣을 수 있는 사람 [{label, value}]: 그 학년도 부서 학생(이름·반만)과 교사"""
    cn = sv.class_name_map()
    students = sorted((s for s in sv.year_students(g["dept_id"], g["year"]) if s.get("status") not in ("졸업", "이동")),
                      key=lambda s: s["name"])
    staff = sorted((s for s in store.all("staff") if s.get("active") != "N" and not s.get("student_id")
                    and auth.in_year(s, g["year"])
                    and (not s.get("dept_ids") or g["dept_id"] in s["dept_ids"].split(","))), key=lambda s: s["name"])
    return [{"label": f"(학생) {s['name']} {cn.get(s.get('class_id'), '')}".strip(), "value": "s:" + s["id"]}
            for s in students] + [{"label": f"(교사) {s['name']}", "value": "t:" + s["id"]} for s in staff]


def _member_form(g, manage, accounts):
    people = _candidates(g)
    return dbc.Card(dbc.CardBody([
        html.Div("구성원 추가", className="fw-bold mb-2"),
        dbc.Row([ui.field("사람", dbc.Select(id="gm-person", options=people), md=6, width=7),
                 ui.field("역할", dbc.Input(id="gm-pos", placeholder="회장/인도/건반"), md=6, width=5)]),
        dbc.Button("구성원 추가", id="gm-add", size="sm", color="primary", className="me-2"),
        dbc.Button([html.I(className="bi bi-key me-1"), "학생 로그인 계정 만들기"], id="gm-accounts", size="sm",
                   color="outline-primary") if accounts else None,
        html.Div(f"이 팀 학생 중 계정이 없는 학생에게 계정을 만듭니다. 아이디는 학생 휴대폰 번호, 처음 비밀번호는 "
                 f"{config.INITIAL_PASSWORD}입니다. " + ("비밀번호 재설정·사용 중지는 '교사' 화면에서 합니다." if manage else ""),
                 className="small text-muted mt-2") if accounts else None,
        None if manage else
        html.Div(("비밀번호 재설정과 사용 중지는" if accounts else "로그인 계정 만들기와 구성원 빼기는") +
                 " 전도사님·부장집사님께 요청하세요.", className="small text-muted mt-2"),
    ]), className="my-3 bg-light")


def _group_form(team, g):
    """지난 학년도 팀 가져오기 / 팀 추가 / 선택한 팀의 이름·종류 수정·삭제"""
    dept, year = auth.current_dept_id(auth.current_user()), auth.current_year()
    years = sorted({x["year"] for x in store.find("groups", dept_id=dept)
                    if x.get("year", "") < year and auth.group_team(x) == team}, reverse=True)
    copy = dbc.Card(dbc.CardBody([
        html.Div("지난 학년도 팀 가져오기", className="fw-bold mb-2"),
        html.Div([dbc.Select(id="gp-src", options=[{"label": f"{y}학년도", "value": y} for y in years], value=years[0],
                             size="sm", style={"maxWidth": "140px"}, className="me-2"),
                  dbc.Button(f"{year}학년도로 가져오기", id={"type": "gp-copy", "team": team}, size="sm", color="primary")],
                 className="d-flex align-items-center"),
        html.Div("팀과 구성원만 가져옵니다(모임·자료·출석 제외). 졸업·이동했거나 새 학년도 명단에 없는 사람은 빠집니다. "
                 "이미 있는 팀에는 빠진 구성원만 채웁니다.", className="small text-muted mt-2"),
    ]), className="mb-3 bg-light") if years else None
    remove = None
    if g:
        n = sv.group_record_counts(g["id"])
        remove = html.Span(dcc.ConfirmDialogProvider(
            dbc.Button("선택한 팀 삭제", size="sm", color="outline-danger"), id="gp-del",
            message=f"{g.get('year')}학년도 '{g['name']}' 팀을 삭제할까요?\n"
                    + ", ".join(f"{k} {v}건" for k, v in n.items())
                    + "이 모두 삭제되며 되돌릴 수 없습니다.\n학생·교사 정보는 지워지지 않지만, "
                      "다른 팀이 없는 학생은 로그인이 중지됩니다."), className="d-inline-block ms-2")
    kind = (g or {}).get("kind") or ("임원" if team == "officers" else "예배팀")
    return html.Div([copy, dbc.Card(dbc.CardBody([
        html.Div("팀 추가·수정·삭제", className="fw-bold mb-2"),
        dbc.Row([ui.field("이름", dbc.Input(id="gp-name", value=(g or {}).get("name", ""),
                                          placeholder="예: 학생회 임원단, 찬양팀"), md=6, width=7),
                 ui.field("종류", dbc.Select(id="gp-kind", options=ui.list_opts(GROUP_KINDS), value=kind), md=6, width=5)]),
        html.Div("종류가 '임원'이면 임원팀 탭에, 나머지는 예배팀 탭에 나옵니다.", className="small text-muted mb-2"),
        dbc.Button("선택한 팀 수정", id="gp-edit", size="sm", color="outline-primary", className="me-2",
                   style=None if g else {"display": "none"}),
        dbc.Button("새 팀으로 추가", id="gp-add", size="sm", color="primary"), remove,
        html.Div(dbc.Select(id="gp-cur", options=[{"label": "-", "value": (g or {}).get("id", "")}],
                            value=(g or {}).get("id", "")), style={"display": "none"}),
    ]), className="mb-3 bg-light")])


# ---------------------------------------------------------------- 권한 확인
def _view(gid):
    u = auth.current_user()
    g = store.get("groups", gid)
    if not auth.can_view_group(u, g):
        raise PreventUpdate
    return u, g


def _run(gid, d):
    """입력 권한과 날짜를 확인. 문제가 있으면 세 번째 값이 안내문"""
    u, g = _view(gid)
    if not auth.can_run_group(u, g):
        return u, g, ui.note("이 팀의 모임을 입력할 권한이 없습니다.", "danger")
    if not d or not sv.parse_date(d):
        return u, g, ui.note("모임 날짜를 선택하세요.", "danger")
    return u, g, None


# ---------------------------------------------------------------- 그룹 선택: 권한·기본 날짜가 팀마다 달라 화면을 새로 엶
clientside_callback(
    """function(gid) {
        const cur = new URLSearchParams(window.location.search).get('group');
        if (gid && gid !== cur) { window.location.href = window.location.pathname + '?group=' + gid; }
        return window.dash_clientside.no_update;
    }""",
    Output("tm-team", "data"), Input("tm-group", "value"), prevent_initial_call=True)


# ---------------------------------------------------------------- 모임 내용
@callback(*[Output(f"tm-{k}", "value") for k in TEXTS], Output("tm-view", "children"),
          Input("tm-date", "value"), Input("tm-group", "value"), State("tm-team", "data"))
def load_meeting(d, gid, team):
    u, g = _view(gid)
    m = (sv.team_meeting(gid, d) if d else None) or {}
    view = None
    if not auth.can_run_group(u, g):
        view = [html.Div([html.Div(LABELS[team][k], className="small text-muted"),
                          html.Div(m[k], style={"whiteSpace": "pre-wrap"})], className="mb-2")
                for k in TEXTS if k in LABELS[team] and m.get(k)] or \
            html.Div("이 날짜에 등록된 모임 내용이 없습니다.", className="text-muted small")
    return [m.get(k, "") for k in TEXTS] + [view]


@callback(Output("tm-msg", "children"), Output("tm-changed", "data"), Input("tm-save", "n_clicks"),
          State("tm-date", "value"), State("tm-group", "value"), State("tm-changed", "data"),
          *[State(f"tm-{k}", "value") for k in TEXTS], prevent_initial_call=True)
def save_meeting(n, d, gid, ver, *vals):
    if not n:
        raise PreventUpdate
    u, g, err = _run(gid, d)
    if err:
        return err, no_update
    data = {k: (v or "").strip() for k, v in zip(TEXTS, vals)}
    if not any(data.values()) and not sv.team_meeting(gid, d):
        return ui.note("모임 내용을 입력하세요.", "danger"), no_update
    if any(len(v) > MAX_TEXT for v in data.values()):
        return ui.note(f"내용이 너무 깁니다. 항목마다 {MAX_TEXT:,}자 이하로 줄이거나 파일로 올리세요.", "danger", 10000), no_update
    try:
        sv.save_team_meeting(u, g, d, data)
    except Exception as e:
        return ui.note(f"저장 실패: {e}", "danger", 8000), no_update
    return ui.note(f"{d} 모임 내용을 저장했습니다."), (ver or 0) + 1


@callback(Output("tm-msg", "children", allow_duplicate=True), Output("tm-changed", "data", allow_duplicate=True),
          Output("tm-deleted", "data"), *[Output(f"tm-{k}", "value", allow_duplicate=True) for k in TEXTS],
          Input("tm-del", "submit_n_clicks"), State("tm-date", "value"), State("tm-group", "value"),
          State("tm-changed", "data"), prevent_initial_call=True)
def delete_meeting(n, d, gid, ver):
    if not n:
        raise PreventUpdate
    u, g, err = _run(gid, d)
    if err:
        return [err] + [no_update] * (len(TEXTS) + 2)
    try:
        sv.delete_team_meeting(u, g, d)
    except Exception as e:
        return [ui.note(f"삭제 실패: {e}", "danger", 8000)] + [no_update] * (len(TEXTS) + 2)
    return [ui.note(f"{d} 모임을 삭제했습니다."), (ver or 0) + 1, n] + [""] * len(TEXTS)


# ---------------------------------------------------------------- 자료
# 너무 큰 파일은 서버(Vercel 요청 크기 제한)까지 가지 못하므로 브라우저에서 먼저 막음
clientside_callback(
    """function(contents, name, mb) {
        if (!contents) { return ['', true]; }
        const size = (contents.length - contents.indexOf(',') - 1) * 3 / 4;
        if (size > mb * 1024 * 1024) {
            return ['⚠️ ' + name + ' 파일이 너무 큽니다 (' + (size / 1048576).toFixed(1) + 'MB). ' + mb + 'MB 이하로 줄여주세요.', true];
        }
        return ['선택한 파일: ' + name, false];
    }""",
    Output("tf-fname", "children"), Output("tf-add", "disabled"),
    Input("tf-file", "contents"), State("tf-file", "filename"), State("tf-limit", "data"))


@callback(Output("tf-msg", "children"), Output("tm-changed", "data", allow_duplicate=True),
          Output("tf-file", "contents"), Output("tf-title", "value"), Input("tf-add", "n_clicks"),
          State("tm-date", "value"), State("tm-group", "value"), State("tf-cat", "value"), State("tf-title", "value"),
          State("tf-file", "contents"), State("tf-file", "filename"), State("tm-changed", "data"),
          prevent_initial_call=True)
def add_file(n, d, gid, cat, title, contents, filename, ver):
    if not n:
        raise PreventUpdate
    u, g, err = _run(gid, d)
    if not err and not contents:
        err = ui.note("파일을 선택하세요.", "danger")
    if err:
        return err, no_update, no_update, no_update
    try:
        fid = sv.save_upload(contents, filename, "team", max_side=2000)  # 악보 글씨가 보이도록 크게
        store.insert("team_files", {"group_id": gid, "date": d, "category": cat, "title": (title or "").strip() or filename,
                                    "file_id": fid, "file_name": filename, "uploaded_by": u["name"]})
    except Exception as e:
        return ui.note(f"업로드 실패: {e}", "danger", 10000), no_update, no_update, no_update
    sv.audit(u, "팀자료업로드", "team_files", fid, f"{g['name']} {d} {filename}")
    return ui.note("자료를 올렸습니다."), (ver or 0) + 1, None, ""


def _can_delete_file(u, g, f):
    return auth.is_full(u) or (auth.can_run_group(u, g) and f.get("uploaded_by") == u["name"])


def _file_link(f):
    return html.A([html.I(className="bi bi-paperclip me-1"), f.get("title") or f.get("file_name")],
                  href=f"/file/{f['file_id']}", target="_blank")


@callback(Output("tm-files", "children"), Input("tm-date", "value"), Input("tm-group", "value"), Input("tm-changed", "data"))
def render_files(d, gid, _):
    u, g = _view(gid)
    files = sorted(store.find("team_files", group_id=gid, date=d or "-"),
                   key=lambda f: (f.get("category", ""), f.get("created_at", "")))
    return [html.Div([ui.badge(f.get("category", ""), "light", "text-dark"), _file_link(f),
                      html.Span(f.get("uploaded_by", ""), className="small-muted ms-2"),
                      dbc.Button("삭제", id={"type": "tf-del", "id": f["id"]}, size="sm", color="link",
                                 className="text-danger ms-auto p-0") if _can_delete_file(u, g, f) else None],
                     className="d-flex align-items-center mb-1") for f in files] or \
        html.Div("이 날짜에 올린 자료가 없습니다.", className="text-muted small")


@callback(Output("tf-msg", "children", allow_duplicate=True), Output("tm-changed", "data", allow_duplicate=True),
          Input({"type": "tf-del", "id": ALL}, "n_clicks"), State("tm-changed", "data"), prevent_initial_call=True)
def delete_file(clicks, ver):
    if not ctx.triggered_id or not any(clicks or []):
        raise PreventUpdate
    f = store.get("team_files", ctx.triggered_id["id"])
    if not f:
        raise PreventUpdate
    u, g = _view(f["group_id"])
    if not _can_delete_file(u, g, f):
        raise PreventUpdate
    try:
        store.delete_file(f["file_id"])
        store.delete("team_files", f["id"])
    except Exception as e:
        return ui.note(f"삭제 실패: {e}", "danger", 8000), no_update
    sv.audit(u, "팀자료삭제", "team_files", f["id"], f.get("title"))
    return ui.note("자료를 삭제했습니다."), (ver or 0) + 1


# ---------------------------------------------------------------- 출석
def _summary(total, statuses):
    return [ui.badge(f"구성원 {total}", "secondary"), ui.badge(f"체크 {sum(1 for s in statuses if s)}", "primary"),
            ui.badge(f"출석 {sum(1 for s in statuses if s in PRESENT_STATUS)}", "success")]


@callback(Output("ta-list", "children"), Output("ta-summary", "children"), Input("tm-date", "value"),
          Input("tm-group", "value"), Input("gp-msg", "children"), Input("tm-deleted", "data"))
def load_attendance(d, gid, _m, _d):
    # 모임 내용이나 자료만 저장했을 때(tm-changed)는 아직 저장하지 않은 출석 체크가 지워지지 않도록 다시 그리지 않음
    u, g = _view(gid)
    if not d:
        return dbc.Alert("모임 날짜를 선택하세요.", color="light"), ""
    edit = auth.can_run_group(u, g)
    recs = sv.team_attendance_on(gid, d)
    people = sv.group_people(g, d)
    rows = []
    for p in people:
        r = recs.get(p["key"], {})
        rows.append(html.Div([
            html.Div([ui.badge(p["position"], "primary") if p["position"] else None,
                      html.Span(p["person"].get("name", "(삭제됨)"), className="fw-bold me-2"),
                      html.Span("교사" if p["kind"] == "t" else "", className="small-muted")], className="mb-2"),
            dbc.RadioItems(id={"type": "ta-st", "key": p["key"]}, value=r.get("status"),
                           options=[{"label": x, "value": x, "disabled": not edit} for x in ATTENDANCE_STATUS],
                           className="att-radio", inputClassName="btn-check",
                           labelClassName="btn btn-outline-secondary btn-sm", inline=True),
            dbc.Input(id={"type": "ta-rs", "key": p["key"]}, value=r.get("reason", ""), placeholder="사유 (선택)",
                      size="sm", className="mt-2", disabled=not edit),
        ], className="att-row"))
    return rows or dbc.Alert("구성원이 없습니다. '구성원' 탭에서 먼저 추가하세요.", color="light"), \
        _summary(len(people), [recs.get(p["key"], {}).get("status") for p in people])


@callback(Output({"type": "ta-st", "key": ALL}, "value"), Input("ta-all", "n_clicks"),
          State({"type": "ta-st", "key": ALL}, "value"), prevent_initial_call=True)
def all_present(n, values):
    if not n:
        raise PreventUpdate
    return [v or "출석" for v in values]


@callback(Output("ta-msg", "children"), Output("ta-summary", "children", allow_duplicate=True),
          Output("tm-changed", "data", allow_duplicate=True), Input("ta-save", "n_clicks"),
          State("tm-date", "value"), State("tm-group", "value"), State({"type": "ta-st", "key": ALL}, "value"),
          State({"type": "ta-st", "key": ALL}, "id"), State({"type": "ta-rs", "key": ALL}, "value"),
          State("tm-changed", "data"), prevent_initial_call=True)
def save_attendance(n, d, gid, statuses, ids, reasons, ver):
    if not n:
        raise PreventUpdate
    u, g, err = _run(gid, d)
    marks = {i["key"]: (st, rs) for i, st, rs in zip(ids, statuses, reasons) if st}
    if not err and not marks:
        err = ui.note("출석을 체크한 사람이 없습니다.", "danger")
    if err:
        return err, no_update, no_update
    try:
        ins, upd = sv.save_team_attendance(u, g, d, marks)
    except Exception as e:
        return ui.note(f"저장 실패: {e}", "danger", 8000), no_update, no_update
    missing = len(ids) - len(marks)
    msg = f"{d} 출석을 저장했습니다 (신규 {ins}건, 수정 {upd}건)."
    if missing:
        msg += f" 체크하지 않은 {missing}명은 저장되지 않았습니다."
    return ui.note(msg, "warning" if missing else "success"), _summary(len(ids), statuses), (ver or 0) + 1


# ---------------------------------------------------------------- 모임 목록
@callback(Output("tm-history", "children"), Input("tm-group", "value"), Input("tm-changed", "data"), State("tm-team", "data"))
def render_history(gid, _, team):
    _view(gid)
    meetings = {m["date"]: m for m in store.find("team_meetings", group_id=gid)}
    files, att = {}, {}
    for f in store.find("team_files", group_id=gid):
        files.setdefault(f["date"], []).append(f)
    for r in store.find("team_attendance", group_id=gid):
        att.setdefault(r["date"], []).append(r)
    today = sv.today().isoformat()
    cards = []
    for d in sv.team_dates(gid):
        m, rs = meetings.get(d, {}), att.get(d, [])
        present = sum(1 for r in rs if r["status"] in PRESENT_STATUS)
        body = [html.Div([ui.badge(d, "light", "text-dark"), ui.badge("예정", "info") if d > today else None,
                          html.Span(m.get("title") or f"{TITLE[team]} 모임", className="fw-bold me-2"),
                          ui.badge(f"출석 {present}/{len(rs)}", "success") if rs else None,
                          html.A("열기", href=f"/{team}?group={gid}&date={d}", className="small ms-auto")],
                         className="d-flex align-items-center flex-wrap"),
                html.Div(m["place"], className="small text-muted") if m.get("place") else None]
        texts = [k for k in ROWS if k in LABELS[team] and m.get(k)]
        if texts:
            body.append(html.Details([html.Summary("내용 보기", className="small")] + [
                html.Div([html.Div(LABELS[team][k], className="text-muted"),
                          html.Div(m[k], style={"whiteSpace": "pre-wrap"})], className="small mt-2") for k in texts]))
        body += [html.Div([ui.badge(f.get("category", ""), "light", "text-dark"), _file_link(f)], className="small")
                 for f in files.get(d, [])]
        cards.append(dbc.Card(dbc.CardBody(body), className="mb-2 shadow-sm"))
    return cards or dbc.Alert("등록된 모임이 없습니다.", color="light")


# ---------------------------------------------------------------- 구성원·팀 관리
@callback(Output("gp-list", "children"), Input("tm-group", "value"), Input("gp-msg", "children"), Input("tm-changed", "data"))
def render_members(gid, _m, _c):
    u, g = _view(gid)
    cn = sv.class_name_map()
    can_edit = auth.has(u, "groups_edit")
    count = {}
    for r in store.find("team_attendance", group_id=gid):
        c = count.setdefault(sv.person_key(r), [0, 0])
        c[0] += r["status"] in PRESENT_STATUS
        c[1] += 1
    rows = []
    show_login = can_remove = auth.can_manage_members(u, g)
    accounts = {a["student_id"]: a for a in store.all("staff") if a.get("student_id")} if show_login else {}

    def login_badge(p):
        if not show_login or p["kind"] != "s" or not p["person"]:
            return None
        a = next((accounts[i] for i in sv.person_ids(p["person"]["id"]) if i in accounts), None)
        if a and auth.account_open(a):
            return ui.badge("로그인 가능", "success", "ms-2")
        if a:
            return ui.badge("로그인 중지", "secondary", "ms-2")
        if not sv.digits(p["person"].get("phone")):
            badge = ui.badge("전화번호 등록 필요", "warning", "ms-2")
            return html.A(badge, href=f"/students/{p['person']['id']}") if can_edit else badge
        return ui.badge("계정 없음", "light", "text-dark border ms-2")

    for p in sv.group_people(g):
        x = p["person"]
        if p["kind"] == "s":
            sub, phone = cn.get(x.get("class_id"), ""), x.get("phone") if auth.can_view_student(u, x) else ""
        else:
            sub, phone = "교사", "" if auth.is_member_role(u) else x.get("phone")
        c = count.get(p["key"])
        rows.append(html.Div([
            ui.badge(p["position"] or "-", "primary"), html.Span(x.get("name", "(삭제됨)"), className="fw-bold me-2"),
            html.Span(sub, className="small-muted me-2"), ui.tel(phone),
            html.Span(f"출석 {c[0]}/{c[1]}", className="small-muted ms-2") if c else None,
            login_badge(p),
            dbc.Button("×", id={"type": "gm-del", "id": p["member_id"]}, size="sm", color="link",
                       className="text-danger ms-auto p-0") if can_remove else None],
            className="d-flex align-items-center mb-1"))
    return dbc.Card(dbc.CardBody([html.Div([html.B(g["name"]), ui.badge(g.get("kind", ""), "light", "text-dark ms-2")],
                                           className="mb-2"),
                                  *(rows or [html.Div("구성원 없음", className="small text-muted")])]),
                    className="mb-2 shadow-sm")


def _group_saved(g, msg):
    team = auth.group_team(g)
    return ui.note([msg + " ", html.A(f"{TITLE[team]} 탭에서 열기", href=f"/{team}?group={g['id']}")], duration=None)


@callback(Output("gp-msg", "children"), Input("gp-add", "n_clicks"), Input("gp-edit", "n_clicks"),
          State("gp-name", "value"), State("gp-kind", "value"), State("gp-cur", "value"), prevent_initial_call=True)
def save_group(n1, n2, name, kind, gid):
    u = auth.current_user()
    if not (n1 or n2) or not auth.has(u, "groups_edit"):
        raise PreventUpdate
    name = (name or "").strip()
    if not name or kind not in GROUP_KINDS:
        return ui.note("팀 이름과 종류를 입력하세요.", "danger")
    if ctx.triggered_id == "gp-edit":
        _view(gid)
        g = store.update("groups", gid, {"name": name, "kind": kind})
        sv.audit(u, "그룹수정", "groups", gid, name)
        return _group_saved(g, f"'{name}' 팀을 수정했습니다.")
    dept, year = auth.current_dept_id(u), auth.current_year()
    if store.find("groups", dept_id=dept, year=year, name=name):
        return ui.note(f"'{name}' 팀이 이미 있습니다. 다른 이름을 쓰거나 '선택한 팀 수정'을 누르세요.", "danger")
    g = store.insert("groups", {"dept_id": dept, "name": name, "kind": kind, "year": year})
    sv.audit(u, "그룹추가", "groups", g["id"], name)
    return _group_saved(g, f"'{name}' 팀을 만들었습니다.")


@callback(Output("gp-msg", "children", allow_duplicate=True), Input({"type": "gp-copy", "team": ALL}, "n_clicks"),
          State("gp-src", "value"), prevent_initial_call=True)
def copy_groups(clicks, src):
    u = auth.current_user()
    if not any(clicks or []) or not ctx.triggered_id or not auth.has(u, "groups_edit"):
        raise PreventUpdate
    team, dst = ctx.triggered_id["team"], auth.current_year()
    if team not in TITLE or not auth.valid_year(src) or src >= dst:
        return ui.note("가져올 학년도를 선택하세요.", "danger")
    r = sv.copy_groups(u, auth.current_dept_id(u), team, src, dst)
    msg = f"{src}학년도에서 새 팀 {r['groups']}개, 구성원 {r['members']}명을 가져왔습니다."
    if r["skipped"]:
        msg += f" {dst}학년도 명단에 없어 빠진 사람: {', '.join(r['skipped'])}."
    return ui.note([msg + " ", html.A(f"{TITLE[team]} 열기", href=f"/{team}")],
                   "warning" if r["skipped"] else "success", duration=None)


@callback(Output("gp-msg", "children", allow_duplicate=True), Input("gp-del", "submit_n_clicks"),
          State("tm-group", "value"), State("tm-team", "data"), prevent_initial_call=True)
def delete_group(n, gid, team):
    if not n:
        raise PreventUpdate
    u, g = _view(gid)
    if not auth.has(u, "groups_edit"):
        raise PreventUpdate
    try:
        sv.delete_group(u, g)
    except Exception as e:
        return ui.note(f"삭제 실패: {e}", "danger", 8000)
    return dcc.Location(id="gp-gone", href=f"/{team}", refresh=True)


@callback(Output("gp-msg", "children", allow_duplicate=True), Input("gm-add", "n_clicks"), State("tm-group", "value"),
          State("gm-person", "value"), State("gm-pos", "value"), prevent_initial_call=True)
def add_member(n, gid, person, pos):
    if not n:
        raise PreventUpdate
    u, g = _view(gid)
    if not auth.can_add_members(u, g):
        raise PreventUpdate
    label = next((p["label"] for p in _candidates(g) if p["value"] == person), None)
    if not label:
        return ui.note("추가할 사람을 선택하세요.", "danger")
    if any(p["key"] == person for p in sv.group_people(g)):
        return ui.note("이미 구성원입니다.", "danger")
    kind, pid = person.split(":", 1)
    store.insert("group_members", {"group_id": gid, "student_id" if kind == "s" else "staff_id": pid, "position": pos or ""})
    sv.audit(u, "팀구성원추가", "group_members", gid, f"{g['name']} {label}")
    return ui.note("구성원을 추가했습니다.")


@callback(Output("gp-msg", "children", allow_duplicate=True), Input("gm-accounts", "n_clicks"),
          State("tm-group", "value"), prevent_initial_call=True)
def make_accounts(n, gid):
    if not n:
        raise PreventUpdate
    u, g = _view(gid)
    if not auth.can_manage_members(u, g):
        raise PreventUpdate
    r = sv.create_team_accounts(u, g)
    msg = f"로그인할 수 있게 된 학생 {len(r['made'])}명" + (f": {', '.join(r['made'])}" if r["made"] else "") + "."
    if r["made"]:
        msg += f" 아이디는 휴대폰 번호, 처음 비밀번호는 {config.INITIAL_PASSWORD}입니다."
    if r["no_phone"]:
        msg += f" 전화번호가 없어 만들지 못함: {', '.join(r['no_phone'])}."
    if r["clash"]:
        msg += f" 같은 번호의 계정이 이미 있어 만들지 못함: {', '.join(r['clash'])}."
    if r["stopped"]:
        msg += f" 사용 중지된 계정(전도사님·부장집사님께 문의): {', '.join(r['stopped'])}."
    return ui.note(msg, "warning" if r["no_phone"] or r["clash"] or r["stopped"] else "success", duration=20000)


@callback(Output("gp-msg", "children", allow_duplicate=True), Input({"type": "gm-del", "id": ALL}, "n_clicks"),
          prevent_initial_call=True)
def del_member(clicks):
    u = auth.current_user()
    if not any(clicks or []) or not ctx.triggered_id:
        raise PreventUpdate
    m = store.get("group_members", ctx.triggered_id["id"])
    if not m:
        raise PreventUpdate
    u, g = _view(m["group_id"])
    if not auth.can_manage_members(u, g):
        raise PreventUpdate
    store.delete("group_members", m["id"])
    x = store.get("students", m["student_id"]) if m.get("student_id") else store.get("staff", m.get("staff_id"))
    sv.audit(u, "팀구성원빼기", "group_members", g["id"], f"{g['name']} {(x or {}).get('name', '')}")
    if m.get("student_id"):
        sv.close_account_if_no_team(m["student_id"])
    return ui.note("구성원을 뺐습니다. 지난 출석 기록은 그대로 남습니다.")

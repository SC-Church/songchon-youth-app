"""교회학교 출석·학생관리 웹앱 (Dash).

실행: python app.py  (로컬)  /  Vercel 은 이 파일의 `app`(= Flask server)을 사용
"""
import logging
import time
from datetime import timedelta
from html import escape
from urllib.parse import quote

import dash
import dash_bootstrap_components as dbc
import flask
from dash import Input, Output, State, dcc, html

import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

server = flask.Flask(__name__)
server.secret_key = config.SECRET_KEY
server.permanent_session_lifetime = timedelta(days=config.SESSION_DAYS)
server.config["MAX_CONTENT_LENGTH"] = (config.MAX_UPLOAD_MB + 5) * 1024 * 1024 * 2
server.config["SESSION_COOKIE_HTTPONLY"] = True
server.config["SESSION_COOKIE_SAMESITE"] = "Lax"

import auth  # noqa: E402
import bootstrap  # noqa: E402
from data import store  # noqa: E402

bootstrap.init()

dash_app = dash.Dash(
    __name__,
    server=server,
    use_pages=True,
    # 부트스트랩 CSS·아이콘은 assets 폴더에 포함되어 있어 외부 CDN 없이 동작합니다.
    suppress_callback_exceptions=True,
    title=config.APP_TITLE,
    update_title=None,
    meta_tags=[
        {"name": "viewport", "content": "width=device-width, initial-scale=1, maximum-scale=1"},
        {"name": "theme-color", "content": "#1c2f5a"},
        {"name": "apple-mobile-web-app-capable", "content": "yes"},
    ],
)
dash_app.index_string = dash_app.index_string.replace(
    "{%favicon%}", '<link rel="manifest" href="/assets/manifest.json">'
                   '<link rel="icon" type="image/png" href="/assets/favicon.png">'
                   '<link rel="apple-touch-icon" href="/assets/icon-192.png">')

# ---------------------------------------------------------------- 로그인 보호
PUBLIC_PREFIXES = ("/login", "/assets/", "/_dash-component-suites/", "/_favicon", "/healthz",
                   "/_reload-hash")


@server.before_request
def require_login():
    p = flask.request.path
    if p.startswith(PUBLIC_PREFIXES):
        return None
    if auth.current_user():
        return None
    if p.startswith("/_dash") or p.startswith("/file/"):
        return flask.Response("로그인이 필요합니다", status=401)
    return flask.redirect("/login?next=" + quote(flask.request.full_path.rstrip("?")))


_fails = {}

LOGIN_HTML = """<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#1c2f5a">
<link rel="manifest" href="/assets/manifest.json"><link rel="icon" type="image/png" href="/assets/favicon.png">
<link rel="apple-touch-icon" href="/assets/icon-192.png">
<title>로그인 - 청소년부 {title}</title><link rel="stylesheet" href="{css}">
<style>
:root{{--navy:#1c2f5a;--gold:#c5a059;--serif:"Nanum Myeongjo","나눔명조","Noto Serif KR","AppleMyungjo","Batang","바탕",serif}}
body{{min-height:100vh;margin:0;display:flex;align-items:center;justify-content:center;padding:24px 14px;
 background:linear-gradient(160deg,rgba(17,29,60,.88) 0%,rgba(28,47,90,.62) 45%,rgba(197,160,89,.35) 100%),
 url(/assets/bg-church.jpg) 62% center/cover no-repeat fixed;color:#26324a}}
.box{{width:100%;max-width:390px;padding:34px 30px 28px;background:rgba(255,253,248,.95);border-radius:18px;
 box-shadow:0 18px 50px rgba(10,20,45,.4);border:1px solid rgba(197,160,89,.55);backdrop-filter:blur(4px)}}
.logo{{display:block;margin:0 auto 14px;height:32px}}
h5{{font-family:var(--serif);color:var(--navy);font-weight:700;letter-spacing:.5px}}
.rule{{width:40px;height:2px;background:var(--gold);margin:10px auto 18px}}
.slogan{{text-align:center;font-family:var(--serif);color:var(--navy);font-size:1.05rem;line-height:1.55;margin:0 0 12px}}
.slogan b{{color:#a9802f;font-size:1.2rem;letter-spacing:1px}}
.verse{{font-family:var(--serif);text-align:center;font-size:.8rem;color:#8a7a58;margin:0 0 20px;line-height:1.5}}
.guide{{background:#f6f1e4;border:1px solid #e9dcc0;border-radius:10px;padding:10px 12px;font-size:.82rem;color:#4a4232;margin-top:16px}}
.guide b{{color:var(--navy)}}
input{{font-size:16px!important}} .form-control:focus{{border-color:var(--gold);box-shadow:0 0 0 .2rem rgba(197,160,89,.25)}}
.btn-holy{{background:var(--navy);border-color:var(--navy);color:#fff;letter-spacing:2px}}
.btn-holy:hover{{background:#2a4a85;color:#fff}}
.foot{{text-align:center;color:rgba(255,255,255,.8);font-size:.75rem;margin-top:16px;letter-spacing:1px}}
</style>
</head><body><div style="width:100%;max-width:390px"><div class="box">
<img class="logo" src="/assets/logo.png" alt="송촌장로교회">
<h5 class="text-center mb-0">청소년부</h5><div class="rule"></div>
<p class="slogan">우리는 믿음의 다음세대<br><b>청소년부 화이팅!</b></p>
<p class="verse">너는 마음을 다하여 여호와를 신뢰하고 네 명철을 의지하지 말라. 너는 범사에 그를 인정하라 그리하면 네 길을 지도하시리라<br><small>잠언 3장 5~6절</small></p>{msg}
<form method="post"><input type="hidden" name="next" value="{next}">
<div class="mb-3"><label class="form-label small">아이디</label><input class="form-control" name="username" autocomplete="username" required autofocus></div>
<div class="mb-3"><label class="form-label small">비밀번호</label><input class="form-control" type="password" name="password" autocomplete="current-password" required></div>
<div class="form-check mb-3"><input class="form-check-input" type="checkbox" id="remember" checked>
<label class="form-check-label small" for="remember">이 기기에 아이디·비밀번호 저장 <span class="text-muted">(공용 기기에서는 꺼주세요)</span></label></div>
<button class="btn btn-holy w-100 py-2">로그인</button></form>
<div class="guide"><div>· 아이디: 등록된 <b>휴대폰 번호</b> (교사·임원팀·예배팀, 예: 01012345678)</div>
<div>· 초기 비밀번호: <b>1225</b></div>
<div>· 처음 로그인한 뒤 <b>내 정보</b>에서 비밀번호를 꼭 바꿔주세요.</div></div></div>
<div class="foot">SONGCHON PRESBYTERIAN CHURCH</div></div>{js}</body></html>"""

# 아이디·비밀번호 저장: 서버로는 보내지 않고 그 기기의 브라우저(localStorage)에만 둡니다.
# 로그인에 실패하면(.alert-danger) 틀린 비밀번호가 다시 채워지지 않도록 비밀번호만 지웁니다.
LOGIN_JS = """<script>
(function () {
  var KEY = "login_saved", form = document.querySelector("form"),
      box = document.getElementById("remember"), saved = {};
  function put(v) { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (e) {} }
  try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) {}
  if (saved.off) box.checked = false;
  if (document.querySelector(".alert-danger") && saved.password) { delete saved.password; put(saved); }
  if (saved.username) form.username.value = saved.username;
  if (saved.password) form.password.value = saved.password;
  box.addEventListener("change", function () { if (!box.checked) put({off: 1}); });
  form.addEventListener("submit", function () {
    put(box.checked ? {username: form.username.value.trim(), password: form.password.value} : {off: 1});
  });
})();
</script>"""


@server.route("/login", methods=["GET", "POST"])
def login():
    msg = ""
    nxt = flask.request.values.get("next", "/")
    if not nxt.startswith("/") or nxt.startswith("//"):
        nxt = "/"
    if flask.request.method == "POST":
        import services
        username = flask.request.form.get("username", "").strip()
        pw = flask.request.form.get("password", "")
        f = _fails.get(username, (0, 0))
        if f[0] >= 5 and time.time() - f[1] < 300:
            msg = "로그인 실패가 많아 5분간 잠겼습니다."
        else:
            user = next((s for s in store.all("staff")
                         if username and s.get("username") in (username, services.digits(username))
                         and auth.account_open(s)), None)
            if user and auth.check_pw(user.get("password_hash"), pw):
                _fails.pop(username, None)
                flask.session.clear()
                flask.session.permanent = True
                flask.session["uid"] = user["id"]
                years = {g["year"] for g in auth.member_groups(user)}
                if years and auth.default_year() not in years:  # 학생은 자기 팀이 있는 학년도로 시작
                    flask.session["year"] = max(years)
                services.audit(user, "로그인")
                return flask.redirect(nxt)
            _fails[username] = (f[0] + 1, time.time())
            msg = "아이디 또는 비밀번호가 올바르지 않습니다."
    return LOGIN_HTML.format(title=escape(config.APP_TITLE), css="/assets/00_bootstrap.min.css",
                             msg=f'<div class="alert alert-danger small">{escape(msg)}</div>' if msg else "",
                             next=escape(nxt), js=LOGIN_JS)


@server.route("/logout")
def logout():
    flask.session.clear()
    return flask.redirect("/login")


@server.route("/dept/<dept_id>")
def switch_dept(dept_id):
    u = auth.current_user()
    if u and dept_id in auth.allowed_dept_ids(u):
        flask.session["dept_id"] = dept_id
    nxt = flask.request.args.get("next", "/")
    return flask.redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")


@server.route("/year/<year>")
def switch_year(year):
    if auth.current_user() and auth.valid_year(year):
        flask.session["year"] = str(year)
    nxt = flask.request.args.get("next", "/")
    return flask.redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")


@server.route("/healthz")
def healthz():
    return "ok"


@server.route("/file/<file_id>")
def get_file(file_id):
    u = auth.current_user()
    if not bootstrap.file_allowed(u, file_id):
        return flask.Response("권한이 없습니다", status=403)
    url = store.file_url(file_id, download=bool(flask.request.args.get("download")))
    if url:  # Supabase: 권한 확인 뒤 짧은 서명 URL 로 넘김 (Vercel 응답 크기 제한 회피)
        resp = flask.redirect(url, code=302)
        resp.headers["Cache-Control"] = "private, max-age=1800"
        return resp
    item = store.read_file(file_id)
    if not item:
        return flask.Response("파일 없음", status=404)
    data, mime, name = item
    resp = flask.Response(data, mimetype=mime)
    inline = mime.startswith("image/") or mime == "application/pdf"
    disp = "inline" if inline and not flask.request.args.get("download") else "attachment"
    resp.headers["Content-Disposition"] = f"{disp}; filename*=UTF-8''{quote(name)}"
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


@server.route("/report/print")
def report_print():
    """예배 보고서 인쇄(PDF 저장)용 페이지"""
    import report_print as rp
    import services
    u = auth.current_user()
    if not auth.has(u, "report_edit"):
        return flask.Response("권한이 없습니다", status=403)
    dept = auth.current_dept_id(u)
    d = flask.request.args.get("date", "")
    if not dept or not services.parse_date(d):
        return flask.Response("날짜가 올바르지 않습니다", status=400)
    dept_name = (store.get("departments", dept) or {}).get("name", "")
    services.audit(u, "예배보고서출력", "reports", "", d)
    return rp.render(dept_name, services.report_data(dept, d, auth.current_year()))


@server.route("/budget/print")
def budget_print():
    """결산 세부내역서 인쇄(PDF 저장)용 페이지"""
    import services
    import settlement_print
    u = auth.current_user()
    if not auth.has(u, "budget_all"):
        return flask.Response("권한이 없습니다", status=403)
    dept = auth.current_dept_id(u)
    year = flask.request.args.get("year") or auth.current_year()
    if not dept or not auth.valid_year(year):
        return flask.Response("연도가 올바르지 않습니다", status=400)
    dept_name = (store.get("departments", dept) or {}).get("name", "")
    services.audit(u, "결산서출력", "expenses", "", year)
    return settlement_print.render(dept_name, services.settlement_data(dept, year))


# ---------------------------------------------------------------- 화면 틀
NAV = [
    ("/", "홈", "bi-house", None),
    ("/attendance", "출석체크", "bi-check2-square", "attendance"),
    ("/attendance/table", "출석표", "bi-table", "attendance_view"),
    ("/report", "예배보고서", "bi-file-earmark-text", "report"),
    ("/sermons", "설교", "bi-book", "sermons"),
    ("/students", "학생", "bi-people", "students"),
    ("/alerts", "결석·심방", "bi-bell", "alerts"),
    ("/newcomers", "새친구", "bi-person-plus", "newcomers"),
    ("/stats", "통계", "bi-bar-chart", "stats"),
    ("/classes", "부서·반", "bi-diagram-3", "classes_manage"),
    ("/staff", "교사", "bi-person-badge", "staff_view"),
    ("/officers", "임원팀", "bi-stars", "officers"),
    ("/worship", "예배팀", "bi-music-note-beamed", "worship"),
    ("/plans", "일정·자료", "bi-calendar3", "docs"),
    ("/budget", "예산", "bi-cash-coin", "budget"),
    ("/feedback", "기능개선", "bi-lightbulb", "feedback"),
    ("/admin", "설정", "bi-gear", "admin"),
]
BOTTOM = ["/", "/attendance", "/students", "/alerts", "/plans", "/feedback"]


def serve_layout():
    u = auth.current_user()
    if not u:
        return html.Div([dcc.Location(id="url"), html.Div("로그인이 필요합니다. ", className="p-4"),
                         html.A("로그인", href="/login")])
    depts = {d["id"]: d for d in store.all("departments")}
    dept_ids = auth.allowed_dept_ids(u)
    cur = auth.current_dept_id(u)
    year = auth.current_year()
    links = [dbc.NavItem(dbc.NavLink([html.I(className=f"bi {ic} me-1"), label], href=href,
                                     active="exact"))
             for href, label, ic, perm in NAV if perm is None or auth.has(u, perm)]
    dept_menu = dbc.DropdownMenu(
        label=depts.get(cur, {}).get("name", "부서 없음"), nav=True, in_navbar=True,
        children=[dbc.DropdownMenuItem(depts[d]["name"], href=f"/dept/{d}", external_link=True)
                  for d in dept_ids], className="me-2") if len(dept_ids) > 1 else \
        html.Span()  # 부서가 하나면 로고 옆 부서명으로 충분
    # 학년도: 반·학생·교사 명단과 출석·심방·새친구·통계가 모두 이 학년도 기준
    year_menu = dbc.DropdownMenu(
        label=f"{year}학년도", nav=True, in_navbar=True, className="me-2 year-menu",
        children=[dbc.DropdownMenuItem("학년도 선택", header=True)] +
                 [dbc.DropdownMenuItem(f"{y}학년도", href=f"/year/{y}", external_link=True, active=y == year)
                  for y in auth.year_options()])
    user_menu = dbc.DropdownMenu(
        label=f"{u['name']}", nav=True, in_navbar=True, align_end=True,
        children=[dbc.DropdownMenuItem(auth.ROLES.get(u["role"], ""), header=True),
                  dbc.DropdownMenuItem("내 정보·비밀번호", href="/me"),
                  dbc.DropdownMenuItem("로그아웃", href="/logout", external_link=True)])
    navbar = dbc.Navbar(dbc.Container([
        dbc.NavbarBrand([html.Img(src="/assets/logo-white.png", className="brand-logo", alt="송촌장로교회"),
                         html.Span(depts.get(cur, {}).get("name") or config.APP_TITLE, className="brand-sub")], href="/"),
        html.Div([year_menu, dept_menu, dbc.NavbarToggler(id="nav-toggle")], className="d-flex align-items-center"),
        dbc.Collapse(dbc.Nav(links + [user_menu], navbar=True, className="ms-auto"),
                     id="nav-collapse", navbar=True, is_open=False),
    ], fluid=True), color=None, dark=True, sticky="top", expand="lg", className="navbar-holy")
    bottom_hrefs = BOTTOM + (["/budget"] + [t for t, r in (("/officers", "officer"), ("/worship", "worship"))
                                            if u["role"] == r or t[1:] in auth.member_teams(u)]
                             if auth.is_member_role(u) else [])
    bottom = html.Div([html.A([html.I(className=f"bi {ic}"), label], href=href, id=f"bn-{i}")
                       for i, (href, label, ic, perm) in enumerate(NAV)
                       if href in bottom_hrefs and (perm is None or auth.has(u, perm))], className="bottom-nav")
    return html.Div([dcc.Location(id="url"), navbar,
                     dbc.Container(dash.page_container, fluid="lg"), bottom])


dash_app.layout = serve_layout


@dash_app.callback(Output("nav-collapse", "is_open"), Input("nav-toggle", "n_clicks"),
              State("nav-collapse", "is_open"), prevent_initial_call=True)
def toggle_nav(n, is_open):
    return not is_open


@dash_app.callback(Output("nav-collapse", "is_open", allow_duplicate=True), Input("url", "pathname"),
              prevent_initial_call=True)
def close_nav(_):
    return False


# Vercel 은 이 파일의 `app` 변수를 WSGI 앱으로 실행합니다 (Dash 객체가 아닌 Flask 서버)
app = server

if __name__ == "__main__":
    import os
    dash_app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8050)), debug=os.environ.get("DEBUG") == "1")

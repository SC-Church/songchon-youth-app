import dash
import dash_bootstrap_components as dbc
from dash import ALL, Input, Output, State, callback, clientside_callback, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store
from data.base import now_str
from data.schema import FEEDBACK_STATUS

dash.register_page(__name__, path="/feedback", title="기능개선", name="기능개선")

MAX_IMAGES = 5
STATUS_COLOR = {"접수": "warning", "검토중": "info", "완료": "success", "보류": "secondary"}


def layout(**_):
    u = auth.current_user()
    if not auth.has(u, "feedback"):
        return ui.denied()
    if not auth.current_dept_id(u):
        return ui.page("기능개선", ui.no_dept())
    form = dbc.Card(dbc.CardBody([
        html.Div("개선 의견 등록", className="fw-bold mb-2"),
        dbc.Row([ui.field("제목 *", dbc.Input(id="fb-title", maxLength=100, placeholder="예: 출석표에서 이름으로 찾고 싶어요"), md=12),
                 ui.field("내용", dbc.Textarea(id="fb-content", rows=4, maxLength=5000,
                                             placeholder="어느 화면에서, 무엇이 불편한지, 어떻게 바뀌면 좋을지 적어주세요"), md=12)]),
        ui.upload("fb-file", f"이미지 추가 (최대 {MAX_IMAGES}장)", accept="image/*", multiple=True),
        dcc.Store(id="fb-imgs", data=[]),
        html.Div(id="fb-preview", className="fb-preview mt-2"),
        html.Div(id="fb-file-msg", className="small text-danger"),
        html.Div("모든 사용자가 볼 수 있습니다. 학생 이름·전화번호 같은 개인정보가 보이지 않게 가려서 올려주세요.",
                 className="small text-muted mt-2"),
        dbc.Button("등록", id="fb-add", size="sm", color="primary", className="mt-2 me-2"),
        dbc.Button("이미지 비우기", id="fb-clear", size="sm", color="link", className="mt-2 p-0"),
    ]), className="mb-3 bg-light")
    return ui.page("기능개선", html.Div(id="fb-msg"), form, html.Div(id="fb-list"),
                   subtitle="앱에서 고치거나 더하면 좋을 점을 자유롭게 남겨주세요.")


# 휴대폰 사진은 커서 서버 요청 크기 제한에 걸리므로 브라우저에서 줄여서 담아 둠
clientside_callback(
    """async function(contents, clear, imgs) {
        const nu = window.dash_clientside.no_update, MAX = %d;
        const show = list => list.map((src, i) => ({namespace: 'dash_html_components', type: 'Img',
                                                    props: {src: src, key: String(i)}}));
        const by = (window.dash_clientside.callback_context.triggered[0] || {}).prop_id || '';
        if (by === 'fb-clear.n_clicks') { return [[], [], '', null]; }
        if (!contents || !contents.length) { return [nu, nu, nu, nu]; }
        const shrink = src => new Promise(resolve => {
            const im = new Image();
            im.onload = () => {
                const k = Math.min(1, 1600 / Math.max(im.width, im.height)), c = document.createElement('canvas');
                c.width = Math.max(1, Math.round(im.width * k)); c.height = Math.max(1, Math.round(im.height * k));
                const g = c.getContext('2d');
                g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(im, 0, 0, c.width, c.height);
                resolve(c.toDataURL('image/jpeg', 0.8));
            };
            im.onerror = () => resolve(null);
            im.src = src;
        });
        let list = (imgs || []).slice(), msg = '';
        for (const src of contents) {
            if (list.length >= MAX) { msg = '이미지는 ' + MAX + '장까지 올릴 수 있습니다.'; break; }
            const s = await shrink(src);
            if (s) { list.push(s); } else { msg = '읽을 수 없는 이미지가 있습니다. JPG나 PNG로 올려주세요.'; }
        }
        return [list, show(list), msg, null];
    }""" % MAX_IMAGES,
    Output("fb-imgs", "data"), Output("fb-preview", "children"), Output("fb-file-msg", "children"),
    Output("fb-file", "contents"), Input("fb-file", "contents"), Input("fb-clear", "n_clicks"), State("fb-imgs", "data"),
    prevent_initial_call=True)


def _images(f):
    return [i for i in (f.get("image_ids") or "").split(",") if i]


def _mine(u, f):
    return f.get("by_id") == u["id"]


def _card(u, f):
    full = auth.is_full(u)
    body = [html.Div([ui.badge(f.get("status") or "접수", STATUS_COLOR.get(f.get("status"), "warning")),
                      html.Span(f["title"], className="fw-bold")]),
            html.Div(f"{f.get('by', '')} · {f.get('created_at', '')[:16]}", className="small-muted mb-2")]
    if f.get("content"):
        body.append(html.Div(f["content"], className="mb-2", style={"whiteSpace": "pre-wrap"}))
    if _images(f):
        body.append(html.Div([html.A(html.Img(src=f"/file/{i}", alt="첨부 이미지"), href=f"/file/{i}", target="_blank")
                              for i in _images(f)], className="fb-images mb-2"))
    if f.get("reply"):
        body.append(html.Div([html.Div(f"답변 · {f.get('reply_by', '')}", className="small-muted"),
                              html.Div(f["reply"], style={"whiteSpace": "pre-wrap"})], className="fb-reply mb-2"))
    if full:
        body.append(html.Details([
            html.Summary("상태·답변", className="small text-primary"),
            dbc.Select(id={"type": "fb-st", "id": f["id"]}, options=ui.list_opts(FEEDBACK_STATUS),
                       value=f.get("status") or "접수", size="sm", className="my-2", style={"maxWidth": "140px"}),
            dbc.Textarea(id={"type": "fb-re", "id": f["id"]}, value=f.get("reply", ""), rows=2, size="sm",
                         placeholder="답변 (선택)"),
            dbc.Button("저장", id={"type": "fb-save", "id": f["id"]}, size="sm", color="primary", className="mt-2")]))
    if full or _mine(u, f):
        body.append(dcc.ConfirmDialogProvider(dbc.Button("삭제", size="sm", color="link", className="text-danger p-0 mt-1"),
                                              id={"type": "fb-del", "id": f["id"]}, message="이 의견과 이미지를 삭제할까요?"))
    return dbc.Card(dbc.CardBody(body), className="mb-3 shadow-sm")


@callback(Output("fb-list", "children"), Input("fb-msg", "children"))
def render(_):
    u = auth.current_user()
    if not auth.has(u, "feedback"):
        raise PreventUpdate
    rows = sorted(store.find("feedback", dept_id=auth.current_dept_id(u)), key=lambda f: f.get("created_at", ""), reverse=True)
    return [_card(u, f) for f in rows] or dbc.Alert("아직 등록된 의견이 없습니다.", color="light")


@callback(Output("fb-msg", "children"), Output("fb-title", "value"), Output("fb-content", "value"),
          Output("fb-imgs", "data", allow_duplicate=True), Output("fb-preview", "children", allow_duplicate=True),
          Output("fb-file-msg", "children", allow_duplicate=True),
          Input("fb-add", "n_clicks"), State("fb-title", "value"), State("fb-content", "value"), State("fb-imgs", "data"),
          prevent_initial_call=True)
def add(n, title, content, imgs):
    u = auth.current_user()
    if not n or not auth.has(u, "feedback"):
        raise PreventUpdate
    keep = (no_update,) * 5
    if not (title or "").strip():
        return ui.note("제목을 입력하세요.", "danger"), *keep
    ids = []
    try:
        for i, src in enumerate((imgs or [])[:MAX_IMAGES], 1):
            ids.append(sv.save_image(src, f"feedback_{i}.jpg", "feedback"))
        f = store.insert("feedback", {"dept_id": auth.current_dept_id(u), "title": title.strip()[:100],
                                      "content": (content or "").strip()[:5000], "image_ids": ",".join(ids), "status": "접수",
                                      "by": u["name"], "by_id": u["id"], "updated_at": now_str()})
    except Exception as e:
        for i in ids:  # 글이 저장되지 않으면 먼저 올린 이미지도 남기지 않음
            store.delete_file(i)
        return ui.note(f"등록 실패: {e}", "danger", 10000), *keep
    sv.audit(u, "개선의견등록", "feedback", f["id"], f["title"])
    return ui.note("의견을 등록했습니다. 감사합니다!"), "", "", [], [], ""


def _triggered_post(u):
    t = ctx.triggered_id
    if not t or not ctx.triggered or not ctx.triggered[0]["value"]:
        raise PreventUpdate
    f = store.get("feedback", t["id"])
    if not f or not auth.has(u, "feedback") or f.get("dept_id") not in auth.allowed_dept_ids(u):
        raise PreventUpdate
    return f


@callback(Output("fb-msg", "children", allow_duplicate=True), Input({"type": "fb-save", "id": ALL}, "n_clicks"),
          State({"type": "fb-st", "id": ALL}, "value"), State({"type": "fb-re", "id": ALL}, "value"),
          State({"type": "fb-st", "id": ALL}, "id"), prevent_initial_call=True)
def answer(_, statuses, replies, ids):
    u = auth.current_user()
    f = _triggered_post(u)
    if not auth.is_full(u):
        raise PreventUpdate
    status, reply = next((s, r) for s, r, i in zip(statuses, replies, ids) if i["id"] == f["id"])
    reply = (reply or "").strip()
    ch = {"status": status if status in FEEDBACK_STATUS else "접수", "reply": reply, "updated_at": now_str()}
    if reply != f.get("reply", ""):
        ch["reply_by"] = u["name"] if reply else ""
    store.update("feedback", f["id"], ch)
    sv.audit(u, "개선의견답변", "feedback", f["id"], f"{f['title']} {ch['status']}")
    return ui.note("저장했습니다.")


@callback(Output("fb-msg", "children", allow_duplicate=True), Input({"type": "fb-del", "id": ALL}, "submit_n_clicks"),
          prevent_initial_call=True)
def delete(_):
    u = auth.current_user()
    f = _triggered_post(u)
    if not (auth.is_full(u) or _mine(u, f)):
        raise PreventUpdate
    store.delete("feedback", f["id"])
    for i in _images(f):
        store.delete_file(i)
    sv.audit(u, "개선의견삭제", "feedback", f["id"], f["title"])
    return ui.note("삭제했습니다.")

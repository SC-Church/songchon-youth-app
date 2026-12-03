"""주일 설교: 전도사님이 매주 말씀(본문)·주제·설교문을 등록하고, 교사들은 읽을 수 있습니다.

같은 날짜의 예배보고서(reports)에 함께 저장되어 보고서의 '본문'·'제목'에 그대로 나옵니다.
"""
import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, callback, html
from dash.exceptions import PreventUpdate

import auth
import services as sv
import ui
from data import store

dash.register_page(__name__, path="/sermons", title="설교", name="설교")

MAX_TEXT = 45000  # 구글 시트 한 칸 한도(50,000자) 안쪽


def layout(date=None, **_):
    u = auth.current_user()
    if not auth.has(u, "sermons"):
        return ui.denied()
    dept = auth.current_dept_id(u)
    if not dept:
        return ui.page("설교", ui.no_dept())
    form = None
    if auth.has(u, "sermons_edit"):
        d = date or sv.last_service_day().isoformat()
        form = dbc.Card(dbc.CardBody([
            html.Div("설교 등록·수정", className="fw-bold mb-2"),
            dbc.Row([
                ui.field("주일 날짜", dbc.Input(id="sm-date", type="date", value=d), md=3, width=12),
                ui.field("말씀 (본문)", dbc.Input(id="sm-scripture", placeholder="예: 이사야 42장 1절"), md=4, width=12),
                ui.field("주제 (제목)", dbc.Input(id="sm-title", placeholder="예: 하나님의 종, 예수님"), md=5, width=12),
                ui.field("설교문", dbc.Textarea(id="sm-text", rows=12, placeholder="설교 원고를 붙여넣으세요."), md=12),
            ]),
            ui.upload("sm-file", "설교 파일 첨부 (선택: 한글·PDF·워드)"),
            html.Div(id="sm-fname", className="small text-muted mt-1"),
            dbc.Checkbox(id="sm-delfile", label="기존 첨부파일 삭제", value=False, className="mt-1"),
            dbc.Button([html.I(className="bi bi-save me-1"), "저장"], id="sm-save", color="primary", className="mt-2"),
        ]), className="mb-3 bg-light")
    return ui.page("주일 설교", form, html.Div(id="sm-msg"), html.Div(id="sm-list"),
                   subtitle="등록한 말씀과 주제는 예배보고서에 자동으로 들어갑니다.")


@callback(Output("sm-scripture", "value"), Output("sm-title", "value"), Output("sm-text", "value"),
          Output("sm-delfile", "value"), Input("sm-date", "value"))
def load(d):
    u = auth.current_user()
    if not d or not auth.has(u, "sermons_edit"):
        raise PreventUpdate
    r = sv.report_row(auth.current_dept_id(u), d) or {}
    return r.get("scripture", ""), r.get("sermon_title", ""), r.get("sermon_text", ""), False


@callback(Output("sm-fname", "children"), Input("sm-file", "filename"), prevent_initial_call=True)
def fname(f):
    return f"선택한 파일: {f}" if f else ""


@callback(Output("sm-msg", "children"), Input("sm-save", "n_clicks"), State("sm-date", "value"),
          State("sm-scripture", "value"), State("sm-title", "value"), State("sm-text", "value"),
          State("sm-file", "contents"), State("sm-file", "filename"), State("sm-delfile", "value"),
          prevent_initial_call=True)
def save(n, d, scripture, title, text, contents, filename, delfile):
    u = auth.current_user()
    if not n or not auth.has(u, "sermons_edit"):
        raise PreventUpdate
    if not d:
        return ui.note("날짜를 입력하세요.", "danger")
    text = (text or "").strip()
    if len(text) > MAX_TEXT:
        return ui.note(f"설교문이 너무 깁니다 ({len(text):,}자). {MAX_TEXT:,}자 이하로 줄이거나 파일로 첨부하세요.", "danger", 10000)
    dept = auth.current_dept_id(u)
    old = sv.report_row(dept, d) or {}
    ch = {"scripture": (scripture or "").strip(), "sermon_title": (title or "").strip(), "sermon_text": text}
    try:
        if contents:
            ch["sermon_file_id"] = sv.save_upload(contents, filename, "sermon", image=False)
            ch["sermon_file_name"] = filename
        elif delfile:
            ch["sermon_file_id"] = ch["sermon_file_name"] = ""
        if old.get("sermon_file_id") and "sermon_file_id" in ch:
            store.delete_file(old["sermon_file_id"])
    except Exception as e:
        return ui.note(f"파일 저장 실패: {e}", "danger", 10000)
    sv.save_report(u, dept, d, ch)
    sv.audit(u, "설교저장", "reports", "", d)
    return ui.note("설교를 저장했습니다.")


@callback(Output("sm-list", "children"), Input("sm-msg", "children"))
def render(_):
    u = auth.current_user()
    if not auth.has(u, "sermons"):
        raise PreventUpdate
    rows = [r for r in store.find("reports", dept_id=auth.current_dept_id(u))
            if r.get("scripture") or r.get("sermon_title") or r.get("sermon_text") or r.get("sermon_file_id")]
    rows.sort(key=lambda r: r["date"], reverse=True)
    cards = []
    for r in rows:
        body = [html.Div([ui.badge(r["date"], "light", "text-dark"),
                          html.Span(r.get("sermon_title") or "(제목 없음)", className="fw-bold")]),
                html.Div(r.get("scripture", ""), className="small text-muted mb-1")]
        if r.get("sermon_file_id"):
            body.append(html.A([html.I(className="bi bi-paperclip me-1"), r.get("sermon_file_name") or "첨부파일"],
                               href=f"/file/{r['sermon_file_id']}", target="_blank", className="small d-block"))
        if r.get("sermon_text"):
            body.append(html.Details([html.Summary("설교문 보기", className="small"),
                                      html.Div(r["sermon_text"], className="mt-2 small",
                                               style={"whiteSpace": "pre-wrap"})]))
        if auth.has(u, "sermons_edit"):
            body.append(html.A("수정", href=f"/sermons?date={r['date']}", className="small"))
        cards.append(dbc.Card(dbc.CardBody(body), className="mb-2 shadow-sm"))
    return cards or [dbc.Alert("등록된 설교가 없습니다.", color="light")]

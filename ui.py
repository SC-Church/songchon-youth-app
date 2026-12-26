"""공통 화면 구성요소."""
import uuid

import dash_bootstrap_components as dbc
from dash import html, dcc


def page(title, *children, actions=None, subtitle=None):
    head = [html.H4(title, className="mb-0 fw-bold")]
    if subtitle:
        head.append(html.Div(subtitle, className="text-muted small"))
    return html.Div([
        html.Div([html.Div(head), html.Div(actions or [], className="d-flex gap-2 flex-wrap")],
                 className="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3"),
        *children,
    ], className="page")


def denied(msg="이 화면을 볼 권한이 없습니다."):
    return dbc.Alert([html.I(className="bi bi-lock me-2"), msg], color="warning", className="mt-3")


def no_dept():
    return dbc.Alert("배정된 부서가 없습니다. 관리자에게 부서 배정을 요청하세요.", color="info", className="mt-3")


def photo_src(file_id):
    return f"/file/{file_id}" if file_id else "/assets/avatar.svg"


def avatar(file_id, size=44):
    return html.Img(src=photo_src(file_id), className="avatar",
                    style={"width": f"{size}px", "height": f"{size}px"})


def note(msg, color="success", duration=4000):
    # key 가 매번 달라야 앞 안내의 사라지는 타이머가 뒤에 나온 안내를 지우지 않음
    return dbc.Alert(msg, key=uuid.uuid4().hex, color=color, dismissable=True, duration=duration, className="py-2")


def field(label, component, width=12, md=6, help=None):
    children = [dbc.Label(label, className="small text-muted mb-1"), component]
    if help:
        children.append(dbc.FormText(help))
    return dbc.Col(children, xs=width, md=md, className="mb-2")


def opts(rows, label="name", value="id", empty=None):
    o = [{"label": r[label], "value": r[value]} for r in rows]
    if empty is not None:
        o = [{"label": empty, "value": ""}] + o
    return o


def list_opts(values):
    return [{"label": v, "value": v} for v in values]


def badge(text, color="secondary", cls=""):
    return dbc.Badge(text, color=color, className=f"me-1 {cls}")


STATUS_COLOR = {"출석": "success", "결석": "danger", "지각": "warning", "온라인": "info", "기타": "secondary"}


def stat_card(title, value, sub=None, icon="bi-people", color="primary", href=None):
    body = dbc.CardBody([
        html.Div([html.I(className=f"bi {icon} fs-4 text-{color}"),
                  html.Div(title, className="small text-muted ms-2")], className="d-flex align-items-center"),
        html.Div(value, className="fs-3 fw-bold mt-1"),
        html.Div(sub or "", className="small text-muted"),
    ])
    card = dbc.Card(body, className="h-100 shadow-sm stat-card")
    return html.A(card, href=href, className="text-decoration-none text-reset") if href else card


def upload(id_, text="파일 선택", accept=None, multiple=False):
    return dcc.Upload(id=id_, children=html.Div([html.I(className="bi bi-upload me-2"), text]),
                      className="upload-box", accept=accept, multiple=multiple, max_size=-1)


def table(header, rows, cls=""):
    return dbc.Table([html.Thead(html.Tr([html.Th(h) for h in header])),
                      html.Tbody([html.Tr([html.Td(c) for c in r]) for r in rows])],
                     bordered=False, hover=True, responsive=True, size="sm",
                     className=f"bg-white {cls}")


def tel(phone):
    if not phone:
        return ""
    return html.A([html.I(className="bi bi-telephone me-1"), phone], href=f"tel:{phone}",
                  className="text-decoration-none")

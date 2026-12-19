import dash

import team_ui

dash.register_page(__name__, path="/worship", title="예배팀", name="예배팀")


def layout(group=None, date=None, **_):
    return team_ui.layout("worship", group, date)

import dash

import team_ui

dash.register_page(__name__, path="/officers", title="임원팀", name="임원팀", redirect_from=["/groups"])


def layout(group=None, date=None, **_):
    return team_ui.layout("officers", group, date)

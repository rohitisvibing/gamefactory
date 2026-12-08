from gameforge.api.routes.projects import latest_agent_status, pick_cover


def test_latest_status_wins_and_superseded_is_ignored():
    rows = [("p", "qa", "succeeded"), ("p", "gameplay", "succeeded"), ("p", "gameplay", "running"), ("p", "qa", "pending"),
            ("p", "release", "superseded")]
    assert latest_agent_status(rows) == {"p": {"qa": "pending", "gameplay": "running"}}


def test_cover_is_gameplay_from_the_newest_build():
    shots = [("a", "qa/v2/screenshots/01-menu.png"), ("b", "qa/v2/screenshots/04-gameplay-b.png"),
             ("c", "qa/v1/screenshots/03-gameplay-a.png")]
    assert pick_cover(shots) == "b"
    assert pick_cover([("m", "qa/v1/screenshots/01-menu.png")]) == "m"
    assert pick_cover([]) is None

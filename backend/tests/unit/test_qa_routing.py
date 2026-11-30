from gameforge.agents.assembly import classify_ts_errors


def test_type_errors_are_routed_to_owning_agent():
    log = ("src/game/scenes/PlayScene.ts(6,11): error TS2322: Type 'string' is not assignable to type 'number'.\n"
           "tests/rules.test.ts(3,1): error TS2304: Cannot find name 'x'.\n"
           "src/kit/ui.ts(1,1): error TS1005: ';' expected.\n")
    bugs = classify_ts_errors(log)
    assert [b["owner_agent"] for b in bugs] == ["gameplay", "gameplay", "assembly"]
    assert all(b["severity"] == "blocker" for b in bugs)


def test_worker_detects_host_suspend():
    from gameforge.worker.__main__ import suspended_for

    assert suspended_for(1000.0, 1030.5, 30) == 0.0          # normal tick
    assert suspended_for(1000.0, 1050.0, 30) == 0.0          # a little late
    assert suspended_for(1000.0, 1180.0, 30) == 150.0        # slept ~2.5 minutes

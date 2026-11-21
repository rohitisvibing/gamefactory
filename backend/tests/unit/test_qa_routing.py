from gameforge.agents.assembly import classify_ts_errors


def test_type_errors_are_routed_to_owning_agent():
    log = ("src/generated/hooks.ts(6,11): error TS2322: Type 'string' is not assignable to type 'number'.\n"
           "src/runtime/core/ui.ts(1,1): error TS1005: ';' expected.\n")
    bugs = classify_ts_errors(log)
    assert [b["owner_agent"] for b in bugs] == ["mechanics", "assembly"]
    assert all(b["severity"] == "blocker" for b in bugs)

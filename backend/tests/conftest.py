import os

import pytest


def pytest_collection_modifyitems(config, items):
    if os.environ.get("GAMEFORGE_INTEGRATION") == "1":
        return
    skip = pytest.mark.skip(reason="set GAMEFORGE_INTEGRATION=1 (requires Postgres + S3 + sandbox image)")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)

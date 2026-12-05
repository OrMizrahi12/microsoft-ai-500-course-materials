"""Tag every test with its pyramid tier, taken from the folder it lives in."""

from __future__ import annotations

import pytest

TIERS = {"unit": "unit", "integration": "integration",
         "regression": "regression", "evals": "eval"}


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        tier = TIERS.get(item.path.parent.name)
        if tier:
            item.add_marker(getattr(pytest.mark, tier))

import json
from pathlib import Path

import pytest

from app.career.option_match import match_label


FIXTURE = Path(__file__).resolve().parents[2] / "apps/browser-extension/fixtures/option-match-cases.json"


@pytest.mark.parametrize("case", json.loads(FIXTURE.read_text(encoding="utf-8")))
def test_shared_option_match(case):
    assert match_label(case["options"], case["wanted"]) == case["expect"]

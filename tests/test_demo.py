"""The recorded demo on the project page must have no dead ends and no missing sound."""
import json
from pathlib import Path

import pytest

DEMO = Path(__file__).parent.parent / "docs" / "demo"


@pytest.mark.parametrize("lang", ["en", "hi"])
def test_every_path_leads_somewhere_and_every_line_has_a_voice(lang):
    book = json.loads((DEMO / f"{lang}.json").read_text("utf-8"))
    assert set(book["gates"]) == {"door", "call", "vendor", "approve"}
    for walk in book["gates"].values():
        replies = [walk["open"]]
        for node in walk["nodes"]:
            assert node["done"] or node["say"]
            for edge in node["say"] + node["tap"]:
                assert 0 <= edge["to"] < len(walk["nodes"])
                replies += [edge["reply"]] if edge["reply"] else []
        for reply in replies:
            assert reply["audio"]
            for name in reply["audio"]:
                assert book["cues"][name] and (DEMO / f"{name}.m4a").stat().st_size

import json
from unittest.mock import patch

from app import llm_service

CFG = {"provider": "openai_compatible", "base_url": "https://example.test/v1", "model": "test-model", "api_key": "key"}
VALID = {"app/main.py", "app/store.py"}


def reply(payload):
    return json.dumps(payload, ensure_ascii=False)


def test_sanitize_anchors_keeps_usable_lines_and_drops_garbage():
    anchors = llm_service.sanitize_anchors([
        {"path": "app/main.py", "line": "7", "end": "9", "label": "入口"},
        {"path": "app/main.py", "line": "7-9", "end": "x"},
        {"path": "app/store.py", "line": True, "end": 0},
        {"path": "app/unknown.py", "line": 3},
        "not-an-anchor",
    ], VALID)
    assert anchors == [
        {"path": "app/main.py", "line": 7, "end": 9, "label": "入口"},
        {"path": "app/main.py", "line": 1, "end": 1, "label": "main.py"},
        {"path": "app/store.py", "line": 1, "end": 1, "label": "store.py"},
    ]


def test_answer_question_ignores_malformed_lists_and_anchor_fields():
    with patch("app.llm_service.call_llm", return_value=reply({
        "answer": "根据静态证据，入口负责参数校验。",
        "keyPoints": "not-a-list",
        "anchors": [{"path": "app/main.py", "line": "3-4"}],
    })):
        answer = llm_service.answer_question_with_llm(CFG, {}, VALID)
    assert answer["keyPoints"] == []
    assert answer["anchors"] == [{"path": "app/main.py", "line": 1, "end": 1, "label": "main.py"}]


def test_explain_change_ignores_non_list_risks_and_suggestions():
    with patch("app.llm_service.call_llm", return_value=reply({
        "headline": "入口校验改动",
        "beforeVsAfter": "补充了空值判断。",
        "riskPoints": {"title": "not-a-list"},
        "testSuggestions": "not-a-list",
    })):
        explained = llm_service.explain_change_with_llm(CFG, {}, VALID)
    assert explained["riskPoints"] == [] and explained["testSuggestions"] == []


def test_sanitize_anchors_falls_back_for_nonfinite_numbers():
    anchors = llm_service.sanitize_anchors([
        {"path": "app/main.py", "line": float("inf"), "end": float("inf")},
    ], VALID)
    assert anchors == [{"path": "app/main.py", "line": 1, "end": 1, "label": "main.py"}]

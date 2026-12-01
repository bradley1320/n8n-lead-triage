"""The workflow's two Code nodes, run for real in Node with n8n's globals faked.

The logic that decides what becomes a row lives in JavaScript inside n8n, so
it is tested where it runs, not reimplemented in Python. Skipped if Node is
not installed (GitHub's Ubuntu runners have it).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from n8n_lead_triage import build, triage

HERE = Path(__file__).parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
SETTINGS = {"business": "Acme Plumbing & Drain", "alert_email": "you@example.com"}


def _node(name: str) -> str:
    return next(n for n in build.build()["nodes"] if n["name"] == name)["parameters"]["jsCode"]


def _run(tmp_path, node_name, items, memory=None, matching=None):
    code = tmp_path / "code.js"
    code.write_text(_node(node_name), encoding="utf-8")
    data = tmp_path / "input.json"
    payload = {"items": items, "settings": SETTINGS, "memory": memory or {}}
    data.write_text(json.dumps({**payload, "matching": matching or []}), encoding="utf-8")
    done = subprocess.run(
        ["node", str(HERE / "run_code_node.mjs"), str(code), str(data)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(done.stdout)


WEBSITE = {"body": {"name": " Dana  Whitfield ", "email": "Dana@Example.com", "message": "Leak!"}}
FORM = {"Name": "Marcus Lee", "Email": "marcus@example.com", "Message": "Repipe next spring"}


def test_both_triggers_become_one_clean_shape(tmp_path):
    out = _run(tmp_path, "Clean up the lead", [WEBSITE, FORM])["out"]
    assert [(o["name"], o["email"], o["source"]) for o in out] == [
        ("Dana Whitfield", "dana@example.com", "website"),
        ("Marcus Lee", "marcus@example.com", "n8n form"),
    ]
    request = out[0]["anthropic_request"]
    assert request["model"] == triage.MODEL
    assert request["output_config"]["format"]["schema"] == triage.SCHEMA
    assert "Business: Acme Plumbing & Drain" in request["messages"][0]["content"]


def test_a_double_submit_is_dropped_and_remembered(tmp_path):
    first = _run(tmp_path, "Clean up the lead", [WEBSITE])
    again = _run(tmp_path, "Clean up the lead", [WEBSITE], memory=first["memory"])
    assert len(first["out"]) == 1 and again["out"] == []


def test_unreachable_or_empty_leads_are_dropped(tmp_path):
    items = [
        {"body": {"name": "No contact", "message": "Do you do drains?"}},
        {"body": {"name": "No message", "email": "x@example.com"}},
        {"body": {"name": "Phone only", "phone": "479-555-0100", "message": "Call me"}},
    ]
    out = _run(tmp_path, "Clean up the lead", items)["out"]
    assert [o["name"] for o in out] == ["Phone only"]


def test_the_honeypot_skips_claude(tmp_path):
    bot = {"body": {**WEBSITE["body"], "website": "http://example.org"}}
    [lead] = _run(tmp_path, "Clean up the lead", [bot])["out"]
    assert lead["is_bot"] and lead["anthropic_request"] is None


def _lead():
    return {"lead_id": "x-1", "name": "Dana", "email": "dana@example.com", "is_bot": False}


def test_claudes_answer_becomes_the_row(tmp_path):
    answer = {
        "model": triage.MODEL,
        "stop_reason": "end_turn",
        "content": [
            {"type": "thinking", "thinking": ""},
            {
                "type": "text",
                "text": json.dumps(
                    {"label": "hot", "summary": "s", "reason": "r", "suggested_reply": "hi"}
                ),
            },
        ],
    }
    [row] = _run(tmp_path, "Prepare the row", [answer], matching=[_lead()])["out"]
    assert list(row) == build.COLUMNS
    assert (row["label"], row["name"], row["model"]) == ("hot", "Dana", triage.MODEL)


def test_a_failed_or_refused_call_still_saves_the_lead_as_unreviewed(tmp_path):
    failed = {**_lead(), "error": {"message": "Authorization failed"}}
    refused = {"model": triage.MODEL, "stop_reason": "refusal", "content": []}
    garbled = {"model": triage.MODEL, "content": [{"type": "text", "text": "not json"}]}
    rows = _run(tmp_path, "Prepare the row", [failed, refused, garbled], matching=[_lead()] * 3)[
        "out"
    ]
    assert [r["label"] for r in rows] == ["unreviewed"] * 3
    assert "Authorization failed" in rows[0]["reason"]
    assert all(r["email"] == "dana@example.com" for r in rows)


def test_a_bot_is_labelled_spam_without_claude(tmp_path):
    [row] = _run(tmp_path, "Prepare the row", [{**_lead(), "is_bot": True}])["out"]
    assert row["label"] == "spam" and "honeypot" in row["reason"]

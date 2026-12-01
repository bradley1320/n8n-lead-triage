import json
from pathlib import Path

from n8n_lead_triage import build, check, cli, triage
from n8n_lead_triage.samples import SAMPLES

ROOT = Path(__file__).parent.parent


def _nodes(workflow):
    return {n["name"]: n for n in workflow["nodes"]}


def test_the_committed_workflow_is_the_current_build():
    # Edit build.py, js/ or triage.py, then `n8n-lead-triage build`: never the JSON.
    committed = json.loads((ROOT / "workflows" / "lead-triage.json").read_text(encoding="utf-8"))
    assert committed == build.build()


def test_the_committed_workflow_passes_its_own_check():
    assert check.problems(build.build()) == []


def test_every_connection_points_at_a_real_node():
    workflow = build.build()
    names = set(_nodes(workflow))
    for source, outputs in workflow["connections"].items():
        assert source in names
        for branch in outputs["main"]:
            assert all(link["node"] in names for link in branch)


def test_claude_request_matches_triage():
    nodes = _nodes(build.build())
    claude = nodes["Ask Claude"]
    headers = {
        h["name"]: h["value"] for h in claude["parameters"]["headerParameters"]["parameters"]
    }
    assert headers == {
        "anthropic-version": triage.API_VERSION,
        "anthropic-beta": triage.FALLBACK_BETA,
    }
    assert claude["onError"] == "continueErrorOutput"
    code = nodes["Clean up the lead"]["parameters"]["jsCode"]
    assert "__STATIC_REQUEST__" not in code
    assert json.dumps(triage.static_request(), indent=2) in code


def test_a_local_build_with_real_settings_fails_the_check():
    local = build.build(
        build.Settings(
            alert_email="owner@gmail.com",
            sheet_id="1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcd",
            credentials={"anthropicApi": "abc123"},
        )
    )
    found = " | ".join(check.problems(local))
    assert "owner@gmail.com" in found
    assert "Sheet id" in found
    assert "credential reference" in found


def test_check_spots_a_pasted_secret():
    workflow = build.build()
    workflow["nodes"][0]["parameters"]["note"] = "sk-ant-api03-" + "x" * 30
    assert any("API key" in p for p in check.problems(workflow))


def test_real_settings_only_go_to_a_local_build(capsys):
    assert cli.main(["build", "--alert-email", "owner@gmail.com"]) == 2
    assert "--local" in capsys.readouterr().err


def test_fresh_send_tags_the_mailbox_not_the_message():
    lead = {"email": "dana@example.com", "message": "Leak"}
    assert cli.tagged(lead, "run1") == {"email": "dana+run1@example.com", "message": "Leak"}
    assert cli.tagged({"message": "no email"}, "run1") == {"message": "no email"}


def test_samples_use_only_made_up_contacts():
    for sample in SAMPLES:
        email = sample["lead"].get("email", "")
        assert not email or email.endswith(("@example.com", "@example.net", "@example.org"))
        phone = sample["lead"].get("phone", "")
        assert not phone or "-555-01" in phone

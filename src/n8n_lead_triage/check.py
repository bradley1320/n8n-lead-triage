"""Checks a workflow file before it is committed or shared.

The committed workflow must carry no personal data and no secrets, and its
Claude node must still send what `triage.py` defines. An n8n export is a JSON
blob nobody reads line by line, which is exactly how a real alert address or
a sheet id ends up public.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from n8n_lead_triage import build, triage

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_SAFE_EMAIL_DOMAINS = ("example.com", "example.net", "example.org")
_SECRETS = re.compile(
    r"sk-ant-[A-Za-z0-9_-]{8,}|GOCSPX-[A-Za-z0-9_-]{8,}|ya29\.[A-Za-z0-9_-]{8,}"
    r"|AIza[0-9A-Za-z_-]{20,}|[0-9]+-[a-z0-9]{20,}\.apps\.googleusercontent\.com"
)
# A Google Sheet id: 40+ characters of base64url in a sheets URL or a sheet_id.
_SHEET_ID = re.compile(r"\b[A-Za-z0-9_-]{40,}\b")


def problems(workflow: dict) -> list[str]:
    text = json.dumps(workflow)
    found: list[str] = []
    for email in sorted(set(_EMAIL.findall(text))):
        if not email.lower().endswith(_SAFE_EMAIL_DOMAINS):
            found.append(f"real-looking email address: {email}")
    if _SECRETS.search(text):
        found.append("something shaped like an API key, client secret or token")
    if _SHEET_ID.search(text):
        found.append("something shaped like a real Google Sheet id")

    nodes = {n["name"]: n for n in workflow.get("nodes", [])}
    for node in nodes.values():
        if node.get("credentials"):
            found.append(f"{node['name']}: carries a credential reference from one instance")

    settings = nodes.get("Settings")
    if settings:
        values = {
            a["name"]: a["value"] for a in settings["parameters"]["assignments"]["assignments"]
        }
        if values.get("alert_email") != build.PLACEHOLDER_EMAIL:
            found.append("Settings: alert_email is not the placeholder")
        if values.get("sheet_id") != build.PLACEHOLDER_SHEET:
            found.append("Settings: sheet_id is not the placeholder")
    else:
        found.append("no Settings node")

    claude = nodes.get("Ask Claude")
    if not claude:
        found.append("no Ask Claude node")
    else:
        params = claude["parameters"]
        if params.get("url") != triage.API_URL:
            found.append("Ask Claude: not the Messages API URL")
        if params.get("nodeCredentialType") != "anthropicApi":
            found.append("Ask Claude: not using the Anthropic credential type")
        if claude.get("onError") != "continueErrorOutput":
            found.append("Ask Claude: a failed call would drop the lead")
        clean = nodes.get("Clean up the lead", {}).get("parameters", {}).get("jsCode", "")
        if json.dumps(triage.MODEL) not in clean or triage.SYSTEM.split("\n")[0][:40] not in clean:
            found.append("Clean up the lead: the Claude request is not the one in triage.py")
    return found


def check_file(path: Path) -> list[str]:
    return problems(json.loads(path.read_text(encoding="utf-8")))

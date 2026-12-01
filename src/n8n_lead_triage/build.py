"""Assemble the n8n workflow JSON from its readable parts.

The workflow is generated, not hand-edited: the two Code nodes live in
`js/*.js`, the Claude prompt and schema in `triage.py`, and this file wires
them into nodes. `workflows/lead-triage.json` in git is the output with
placeholder settings and no credentials; a local build fills in the owner's
alert address, sheet and credential ids and goes to `_local/` (gitignored),
so a real address can never reach the committed file.

Node versions are pinned to ones whose parameter shapes are known to work on
n8n 3.4.1, not each node's newest version.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path

from n8n_lead_triage import triage

WORKFLOW_ID = "leadTriageDemo01"  # fixed, so a re-import updates instead of duplicating
WORKFLOW_NAME = "Lead triage: form to Claude to Google Sheets"
WEBHOOK_PATH = "lead"
COLUMNS = [
    "received_at",
    "label",
    "summary",
    "reason",
    "suggested_reply",
    "name",
    "email",
    "phone",
    "company",
    "message",
    "source",
    "model",
    "lead_id",
]
ALERT_LABELS = ["hot", "unreviewed"]
PLACEHOLDER_EMAIL = "you@example.com"
PLACEHOLDER_SHEET = "YOUR_GOOGLE_SHEET_ID"
DEMO_BUSINESS = "Acme Plumbing & Drain, a residential plumber (a demo business)"
_NS = uuid.UUID("6f3e2b1a-0c4d-4e5f-8a9b-1c2d3e4f5a6b")


@dataclass
class Settings:
    business: str = DEMO_BUSINESS
    alert_email: str = PLACEHOLDER_EMAIL
    sheet_id: str = PLACEHOLDER_SHEET
    # n8n credential ids on the owner's instance; empty in the committed file,
    # so an importer picks their own credentials in the editor.
    credentials: dict[str, str] = field(default_factory=dict)
    # Local testing only: answer the webhook with the finished row instead of
    # at once, and leave out Google so Claude can be tested before sign-in.
    debug_response: bool = False
    include_google: bool = True


def _id(name: str) -> str:
    """Stable ids, so two builds of the same workflow diff cleanly."""
    return str(uuid.uuid5(_NS, name))


def _js(name: str, **values) -> str:
    code = files("n8n_lead_triage").joinpath("js", name).read_text(encoding="utf-8")
    for key, value in values.items():
        code = code.replace(f"__{key}__", json.dumps(value, indent=2))
    return code


def _condition(name: str, expression: str) -> dict:
    """An If node condition: `expression` must evaluate to true."""
    return {
        "conditions": {
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose"},
            "conditions": [
                {
                    "id": _id(f"{name}/condition"),
                    "leftValue": expression,
                    "rightValue": "",
                    "operator": {"type": "boolean", "operation": "true", "singleValue": True},
                }
            ],
            "combinator": "and",
        },
        "options": {},
    }


def _node(name, type_, version, position, parameters, **extra) -> dict:
    node = {
        "id": _id(name),
        "name": name,
        "type": type_,
        "typeVersion": version,
        "position": list(position),
        "parameters": parameters,
    }
    node.update(extra)
    return node


def _credential(settings: Settings, kind: str, name: str) -> dict:
    cid = settings.credentials.get(kind)
    return {"credentials": {kind: {"id": cid, "name": name}}} if cid else {}


def build(settings: Settings | None = None) -> dict:
    s = settings or Settings()
    sheet = "={{ $('Settings').first().json.sheet_id }}"
    nodes = [
        _node(
            "Website form",
            "n8n-nodes-base.webhook",
            2,
            (0, 0),
            {
                "httpMethod": "POST",
                "path": WEBHOOK_PATH,
                "responseMode": "lastNode" if s.debug_response else "onReceived",
                "options": {},
            },
            webhookId=_id("webhook"),
        ),
        _node(
            "Contact form",
            "n8n-nodes-base.formTrigger",
            2.2,
            (0, 220),
            {
                "formTitle": "Get in touch",
                "formDescription": "Tell us what you need and we'll get back to you.",
                "formFields": {
                    "values": [
                        {"fieldLabel": "Name", "requiredField": True},
                        {"fieldLabel": "Email", "fieldType": "email", "requiredField": True},
                        {"fieldLabel": "Phone"},
                        {"fieldLabel": "Company"},
                        {"fieldLabel": "Message", "fieldType": "textarea", "requiredField": True},
                    ]
                },
                "options": {"appendAttribution": False},
            },
            webhookId=_id("form"),
        ),
        _node(
            "Settings",
            "n8n-nodes-base.set",
            3.4,
            (240, 100),
            {
                "assignments": {
                    "assignments": [
                        {"id": _id(f"settings/{k}"), "name": k, "value": v, "type": "string"}
                        for k, v in (
                            ("business", s.business),
                            ("alert_email", s.alert_email),
                            ("sheet_id", s.sheet_id),
                        )
                    ]
                },
                "includeOtherFields": True,
                "options": {},
            },
        ),
        _node(
            "Clean up the lead",
            "n8n-nodes-base.code",
            2,
            (480, 100),
            {"jsCode": _js("clean_lead.js", STATIC_REQUEST=triage.static_request())},
        ),
        _node(
            "Caught by the honeypot?",
            "n8n-nodes-base.if",
            2.2,
            (720, 100),
            _condition("honeypot", "={{ $json.is_bot }}"),
        ),
        _node(
            "Ask Claude",
            "n8n-nodes-base.httpRequest",
            4.2,
            (960, 200),
            {
                "method": "POST",
                "url": triage.API_URL,
                "authentication": "predefinedCredentialType",
                "nodeCredentialType": "anthropicApi",
                "sendHeaders": True,
                "headerParameters": {
                    "parameters": [
                        {"name": "anthropic-version", "value": triage.API_VERSION},
                        {"name": "anthropic-beta", "value": triage.FALLBACK_BETA},
                    ]
                },
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": "={{ JSON.stringify($json.anthropic_request) }}",
                "options": {"timeout": 120000},
            },
            # A failed call goes out the error output to "Prepare the row",
            # which saves the lead as "unreviewed": the lead is never dropped.
            onError="continueErrorOutput",
            retryOnFail=True,
            maxTries=3,
            waitBetweenTries=5000,
            **_credential(s, "anthropicApi", "Anthropic account"),
        ),
        _node(
            "Prepare the row",
            "n8n-nodes-base.code",
            2,
            (1200, 100),
            {
                "jsCode": _js(
                    "prepare_row.js", COLUMNS=COLUMNS, LABELS=triage.LABELS + ["unreviewed"]
                )
            },
        ),
    ]
    connections = {
        "Website form": {"main": [[{"node": "Settings", "type": "main", "index": 0}]]},
        "Contact form": {"main": [[{"node": "Settings", "type": "main", "index": 0}]]},
        "Settings": {"main": [[{"node": "Clean up the lead", "type": "main", "index": 0}]]},
        "Clean up the lead": {
            "main": [[{"node": "Caught by the honeypot?", "type": "main", "index": 0}]]
        },
        "Caught by the honeypot?": {
            "main": [
                [{"node": "Prepare the row", "type": "main", "index": 0}],
                [{"node": "Ask Claude", "type": "main", "index": 0}],
            ]
        },
        "Ask Claude": {
            "main": [
                [{"node": "Prepare the row", "type": "main", "index": 0}],
                [{"node": "Prepare the row", "type": "main", "index": 0}],
            ]
        },
    }

    if s.include_google:
        alert = " || ".join(f"$json.label === '{label}'" for label in ALERT_LABELS)
        nodes += [
            _node(
                "Save to Google Sheets",
                "n8n-nodes-base.googleSheets",
                4.5,
                (1440, 0),
                {
                    "operation": "append",
                    "documentId": {"__rl": True, "mode": "id", "value": sheet},
                    "sheetName": {
                        "__rl": True,
                        "mode": "name",
                        "value": "={{ $json.label === 'spam' ? 'Spam' : 'Leads' }}",
                    },
                    "columns": {
                        "mappingMode": "autoMapInputData",
                        "value": {},
                        "matchingColumns": [],
                        "schema": [],
                    },
                    "options": {},
                },
                **_credential(s, "googleSheetsOAuth2Api", "Google Sheets account"),
            ),
            _node(
                "Needs an alert?",
                "n8n-nodes-base.if",
                2.2,
                (1440, 220),
                _condition("alert", "={{ " + alert + " }}"),
            ),
            _node(
                "Email the owner",
                "n8n-nodes-base.gmail",
                2.1,
                (1680, 200),
                {
                    "sendTo": "={{ $('Settings').first().json.alert_email }}",
                    "subject": "={{ $json.label === 'hot' ? 'Hot lead' : 'Lead to check' }}: "
                    "{{ $json.name || $json.email }}",
                    "emailType": "text",
                    "message": "={{ $json.summary || $json.reason }}\n\n"
                    "From: {{ $json.name }} <{{ $json.email }}> {{ $json.phone }}\n"
                    "Company: {{ $json.company }}\n\n"
                    "Their message:\n{{ $json.message }}\n\n"
                    "Suggested reply:\n{{ $json.suggested_reply }}\n\n"
                    "Why: {{ $json.reason }}\n"
                    "All leads: https://docs.google.com/spreadsheets/d/"
                    "{{ $('Settings').first().json.sheet_id }}",
                    "options": {"appendAttribution": False},
                },
                **_credential(s, "gmailOAuth2", "Gmail account"),
            ),
        ]
        connections["Prepare the row"] = {
            "main": [
                [
                    {"node": "Save to Google Sheets", "type": "main", "index": 0},
                    {"node": "Needs an alert?", "type": "main", "index": 0},
                ]
            ]
        }
        connections["Needs an alert?"] = {
            "main": [[{"node": "Email the owner", "type": "main", "index": 0}], []]
        }

    return {
        "id": WORKFLOW_ID,
        "name": WORKFLOW_NAME,
        "nodes": nodes,
        "connections": connections,
        "settings": {"executionOrder": "v1"},
        "active": False,
        "pinData": {},
        "tags": [],
    }


def write(workflow: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    # LF on every OS: on Windows write_text emits CRLF, and git sees a change.
    text = json.dumps(workflow, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path

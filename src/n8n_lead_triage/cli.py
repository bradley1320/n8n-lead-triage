"""Build, check and exercise the lead triage workflow.

n8n-lead-triage build                     the committed file: placeholders, no credentials
n8n-lead-triage build --local --alert-email you@gmail.com --sheet-id <ID> ...
n8n-lead-triage check                     scan the committed file for personal data and secrets
n8n-lead-triage send                      post the sample leads to the local webhook
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from n8n_lead_triage import build, check
from n8n_lead_triage.samples import SAMPLES

PROG = "n8n-lead-triage"
COMMITTED = Path("workflows/lead-triage.json")
LOCAL = Path("workflows/_local/lead-triage.json")  # gitignored by the `_*/` rule
WEBHOOK = f"http://localhost:5678/webhook/{build.WEBHOOK_PATH}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=PROG, description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")

    b = sub.add_parser("build", help="write the workflow JSON")
    b.add_argument("--local", action="store_true", help=f"real settings, written to {LOCAL}")
    b.add_argument("--alert-email", default=build.PLACEHOLDER_EMAIL)
    b.add_argument("--sheet-id", default=build.PLACEHOLDER_SHEET)
    b.add_argument("--business", default=build.DEMO_BUSINESS)
    for kind in ("anthropic", "google-sheets", "gmail"):
        b.add_argument(f"--{kind}-credential", default="", help="n8n credential id")
    b.add_argument("--debug", action="store_true", help="webhook answers with the finished row")
    b.add_argument("--no-google", action="store_true", help="stop after the row (no Sheets/Gmail)")

    c = sub.add_parser("check", help="scan a workflow file for personal data and secrets")
    c.add_argument("path", nargs="?", type=Path, default=COMMITTED)

    s = sub.add_parser("send", help="post the sample leads to the webhook")
    s.add_argument("--url", default=WEBHOOK)
    s.add_argument("--only", help="send just the sample with this key")
    s.add_argument(
        "--fresh",
        action="store_true",
        help="tag each email (name+run123@example.com) so a rerun is not dropped as a repeat",
    )
    return parser


def run_build(args) -> int:
    credentials = {
        k: v
        for k, v in {
            "anthropicApi": args.anthropic_credential,
            "googleSheetsOAuth2Api": args.google_sheets_credential,
            "gmailOAuth2": args.gmail_credential,
        }.items()
        if v
    }
    if not args.local and (
        credentials
        or args.alert_email != build.PLACEHOLDER_EMAIL
        or args.sheet_id != build.PLACEHOLDER_SHEET
    ):
        print(f"{PROG}: real settings only go into a --local build", file=sys.stderr)
        return 2
    settings = build.Settings(
        business=args.business,
        alert_email=args.alert_email,
        sheet_id=args.sheet_id,
        credentials=credentials,
        debug_response=args.debug,
        include_google=not args.no_google,
    )
    path = build.write(build.build(settings), LOCAL if args.local else COMMITTED)
    print(f"wrote {path}")
    return 0


def run_check(args) -> int:
    found = check.check_file(args.path)
    for problem in found:
        print(f"  {problem}")
    print(f"{args.path}: {'OK' if not found else f'{len(found)} problems'}")
    return 1 if found else 0


def post(url: str, lead: dict) -> tuple[int, str]:
    req = urllib.request.Request(
        url, data=json.dumps(lead).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def tagged(lead: dict, tag: str) -> dict:
    """Plus-addressing: the same mailbox to a person, a different lead to the
    dedupe step, which drops an identical lead seen in the last 24 hours."""
    if "@" not in lead.get("email", ""):
        return lead
    user, domain = lead["email"].split("@", 1)
    return {**lead, "email": f"{user}+{tag}@{domain}"}


def run_send(args) -> int:
    wrong = 0
    tag = f"run{int(time.time())}"
    for sample in SAMPLES:
        if args.only and sample["key"] != args.only:
            continue
        lead = tagged(sample["lead"], tag) if args.fresh else sample["lead"]
        status, body = post(args.url, lead)
        try:
            data = json.loads(body) if body else {}
        except ValueError:
            data = {}
        row = data[0] if isinstance(data, list) and data else data
        label = row.get("label") if isinstance(row, dict) else None
        expect = sample["expect"]
        if label is None:
            if "started" in body.lower():
                # The production webhook answers at once, before triage: nothing to compare.
                print(f"      {sample['key']:18} sent (HTTP {status}); check the sheet")
            elif expect is None:
                print(f"  ok  {sample['key']:18} dropped, as it should be")
            else:
                wrong += 1
                print(f"  BAD {sample['key']:18} no row came back (HTTP {status})")
            continue
        ok = label == expect
        wrong += not ok
        mark = "ok " if ok else "BAD"
        detail = row.get("summary") if ok else (row.get("reason") or row.get("summary"))
        print(f"  {mark} {sample['key']:18} {label:10} {str(detail or '')[:90]}")
    return 1 if wrong else 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {"build": run_build, "check": run_check, "send": run_send}
    if args.command not in handlers:
        parser.print_help()
        return 0
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

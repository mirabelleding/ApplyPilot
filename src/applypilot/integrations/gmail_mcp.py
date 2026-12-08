import json
import os
import time

from mcp.server import MCPServer

from applypilot.integrations.gmail import GmailAuthorizationRequired, GmailMailboxMismatch, get_gmail_service
from applypilot.integrations.recruitment_mail import poll_mailbox

mcp = MCPServer("ApplyPilot Gmail")


@mcp.tool()
def mailbox_status() -> dict:
    """Check the authorized recruitment mailbox."""
    try:
        service = get_gmail_service()
        profile = service.users().getProfile(userId="me").execute()
        return {"status": "ok", "authenticated": True, "email": profile["emailAddress"]}
    except GmailAuthorizationRequired:
        return {"status": "gmail_auth_required", "authenticated": False}
    except GmailMailboxMismatch:
        return {"status": "gmail_unavailable", "authenticated": False, "reason": "mailbox_mismatch"}
    except Exception:
        return {"status": "gmail_unavailable", "authenticated": False}


@mcp.tool()
def check_recruitment_email() -> dict:
    """Report recent verification delivery metadata for the current application only.

    No message bodies, subjects, codes, or URLs are returned. The applicant
    must complete any verification challenge themselves.
    """
    try:
        context = json.loads(os.environ.get("APPLYPILOT_MAIL_CONTEXT", ""))
        scope, started_at = context["scope"], float(context["started_at"])
        if not isinstance(scope, dict) or not {"provider", "tenant", "host", "key"} <= scope.keys():
            raise ValueError("Missing scope")
    except (ValueError, KeyError, TypeError):
        return {"status": "ambiguous_verification", "matching_messages": 0}
    try:
        service = get_gmail_service()
        mailbox = service.users().getProfile(userId="me").execute()["emailAddress"]
        return poll_mailbox(service, scope, mailbox, started_at)
    except GmailAuthorizationRequired:
        return {"status": "gmail_auth_required", "matching_messages": 0}
    except Exception:
        return {"status": "gmail_unavailable", "matching_messages": 0}


@mcp.tool()
def check_test_email() -> dict:
    """Check for a recent synthetic ApplyPilot test email."""
    service = get_gmail_service()
    messages = service.users().messages()

    result = messages.list(
        userId="me",
        q='from:me to:me subject:"ApplyPilot MCP Test" newer_than:1d -in:trash', # handling of employer's email in spam
        includeSpamTrash=True,
        maxResults=20,
    ).execute()
    count = 0

    for item in result.get("messages", []):
        message = messages.get(
            userId="me",
            id=item["id"],
            format="metadata",
            metadataHeaders=["Subject"],
        ).execute()

        headers = {
            h["name"].lower(): h["value"]
            for h in message["payload"]["headers"]
        }

        age = time.time() - int(message["internalDate"]) / 1000

        if (
            headers.get("subject") == "ApplyPilot MCP Test"
            and 0 <= age <= 3600
        ):
            count += 1

    return {
        "received": count == 1 and not result.get("nextPageToken"),
        "matching_messages": count,
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")

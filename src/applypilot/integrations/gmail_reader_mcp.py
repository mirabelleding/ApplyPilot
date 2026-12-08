"""Read-only Gmail tools for a separate, user-supervised correspondence client.

Do not register this server with the unattended application agent.
The application-specific gmail_mcp server remains unchanged.
"""

from __future__ import annotations

import base64
import os
from email import policy
from email.parser import BytesParser

from mcp.server import MCPServer

from applypilot.integrations.gmail import get_gmail_service

mcp = MCPServer("ApplyPilot Gmail Reader")

_HEADERS = ("From", "To", "Subject", "Date")
_MAX_BODY_CHARS = 50_000


def _mail_service():
    if os.environ.get("APPLYPILOT_MAIL_CONTEXT"):
        raise RuntimeError("The correspondence reader is not an application-agent tool.")

    return get_gmail_service()


def _decode_message(raw: str) -> dict:
    """Decode a MIME message without opening links or returning attachments."""
    encoded = raw.encode("ascii")
    decoded = base64.urlsafe_b64decode(encoded + b"=" * (-len(encoded) % 4))
    message = BytesParser(policy=policy.default).parsebytes(decoded)
    result = {
        "headers": {name.lower(): str(message.get(name, "")) for name in _HEADERS},
    }

    for kind in ("plain", "html"):
        part = message.get_body(preferencelist=(kind,))
        body = part.get_content() if part is not None else ""

        if not isinstance(body, str):
            body = ""

        result[kind] = body[:_MAX_BODY_CHARS]
        result[f"{kind}_truncated"] = len(body) > _MAX_BODY_CHARS

    return result


@mcp.tool()
def search_emails(query: str, limit: int = 20, page_token: str | None = None) -> dict:
    """Search the authorized mailbox using Gmail search syntax for correspondence review."""
    if not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50.")

    messages = _mail_service().users().messages()
    params = {"userId": "me", "q": query, "maxResults": limit}

    if page_token:
        params["pageToken"] = page_token

    response = messages.list(**params).execute()
    results = []

    for item in response.get("messages", []):
        message = messages.get(
            userId="me",
            id=item["id"],
            format="metadata",
            metadataHeaders=list(_HEADERS),
        ).execute()
        headers = {
            header["name"].lower(): header["value"]
            for header in message.get("payload", {}).get("headers", [])
        }
        results.append({
            "id": item["id"],
            "thread_id": item.get("threadId"),
            "headers": headers,
        })

    return {"messages": results, "next_page_token": response.get("nextPageToken")}


@mcp.tool()
def read_email(message_id: str) -> dict:
    """Read the selected correspondence message; return inert plain text and HTML."""
    if not message_id.strip():
        raise ValueError("message_id must not be empty.")

    response = _mail_service().users().messages().get(
        userId="me",
        id=message_id,
        format="raw",
    ).execute()

    return {
        "id": response["id"],
        "thread_id": response.get("threadId"),
        **_decode_message(response["raw"]),
    }


def main() -> None:
    if os.environ.get("APPLYPILOT_MAIL_CONTEXT"):
        raise RuntimeError("The correspondence reader is not an application-agent tool.")

    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

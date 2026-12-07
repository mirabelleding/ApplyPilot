import time

from mcp.server import MCPServer

from applypilot.integrations.gmail import get_gmail_service

mcp = MCPServer("ApplyPilot Gmail")


@mcp.tool()
def mailbox_status() -> dict:
    """Check the authorized recruitment mailbox."""
    service = get_gmail_service()

    profile = service.users().getProfile(userId="me").execute()

    return {
        "authenticated": True,
        "email": profile["emailAddress"],
    }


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
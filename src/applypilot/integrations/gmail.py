from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from applypilot.config import (
    GMAIL_CREDENTIALS_PATH,
    GMAIL_DIR,
    GMAIL_TOKEN_PATH,
    load_profile,
)

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly"
]


def get_gmail_service(*, interactive: bool = False):
    credentials = None

    if GMAIL_TOKEN_PATH.exists():
        credentials = Credentials.from_authorized_user_file(
            str(GMAIL_TOKEN_PATH),
            SCOPES,
        )

    if not credentials or not credentials.valid:
        if credentials and credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
        elif interactive:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(GMAIL_CREDENTIALS_PATH),
                SCOPES,
            )
            credentials = flow.run_local_server(port=0)
        else:
            raise RuntimeError("Gmail authorization required.")

        GMAIL_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)

        GMAIL_TOKEN_PATH.touch(mode=0o600, exist_ok=True)
        GMAIL_TOKEN_PATH.chmod(0o600)
        GMAIL_TOKEN_PATH.write_text(
            credentials.to_json(),
            encoding="utf-8",
        )

    service = build("gmail", "v1", credentials=credentials)

    expected_email = load_profile()["portal_credentials"]["email"]

    actual_email = (
        service.users()
        .getProfile(userId="me")
        .execute()["emailAddress"]
    )

    if actual_email.casefold() != expected_email.casefold():
        raise RuntimeError(
            "Authorized Gmail account does not match portal credentials."
        )

    return service


if __name__ == "__main__":
    service = get_gmail_service(interactive=True)

    account = service.users().getProfile(userId="me").execute()
    print(f"Authorized Gmail account: {account['emailAddress']}")
"""Securely store and apply Windchill credentials for Edge automation.

The password is stored in Windows Credential Manager for the Windows account
running this application.  It is never written to this repository or to the
Edge profile.  Run this file with ``set`` once to create/update the credential.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import secrets
import time
import urllib.request
from urllib.parse import urlparse

from common.utils.preferences import load_preferences, save_preferences


CREDENTIAL_SITES = {
    "windchill": {
        "label": "Windchill",
        "target": os.environ.get("WINDCHILL_CREDENTIAL_TARGET", "VCEOpsPlatform/WindchillAutomation"),
        "url": "https://testvcewindchill.got.volvo.net/Windchill/app/",
        "hosts": (
            "vcewindchill.got.volvo.net",
            "testvcewindchill.got.volvo.net",
            "qavcewindchill.got.volvo.net",
            "devavcewindchill.got.volvo.net",
        ),
    },
    "ptc": {
        "label": "PTC Support",
        "target": "VCEOpsPlatform/PTCAutomation",
        "url": "https://support.ptc.com/",
        "hosts": ("ptc.com", "www.ptc.com", "support.ptc.com", "sso.ptc.com"),
    },
    "snow": {
        "label": "ServiceNow",
        "target": "VCEOpsPlatform/ServiceNowAutomation",
        "url": "https://volvoitsm.service-now.com/",
        "hosts": ("volvoitsm.service-now.com",),
    },
    "azure": {
        "label": "Azure DevOps",
        "target": "VCEOpsPlatform/AzureAutomation",
        "url": "https://dev.azure.com/",
        "hosts": ("dev.azure.com",),
    },
    "outlook": {
        "label": "Outlook",
        "target": "VCEOpsPlatform/Outlook",
        "url": "https://outlook.office.com/mail/",
        "hosts": ("outlook.office.com",),
        "username_label": "Email",
    },
}
CREDENTIAL_TARGET = CREDENTIAL_SITES["windchill"]["target"]
WINDCHILL_HOST = CREDENTIAL_SITES["windchill"]["hosts"][0]
_PREFERENCE_KEY = "edge_automation_credentials"


def _site(site: str) -> dict:
    try:
        return credential_sites()[site]
    except KeyError as exc:
        raise ValueError(f"Unknown credential site: {site}") from exc


def credential_sites() -> dict:
    """Return built-in and administrator-added automation sites."""
    saved = load_preferences(_PREFERENCE_KEY, {"custom_sites": {}})
    custom = saved.get("custom_sites") or {}
    sites = dict(CREDENTIAL_SITES)
    sites.update({key: value for key, value in custom.items() if isinstance(value, dict)})
    return sites


def create_credential_site(label: str, url: str) -> str:
    """Persist a custom site definition and return its unguessable row key."""
    label = (label or "").strip()
    url = (url or "").strip()
    parsed = urlparse(url)
    if not label:
        raise ValueError("A credential name is required.")
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("A valid HTTPS URL is required.")
    key = f"custom_{secrets.token_hex(8)}"
    save_preferences(_PREFERENCE_KEY, {"custom_sites": {key: {
        "label": label,
        "target": f"VCEOpsPlatform/EdgeAutomation/{key}",
        "url": url,
        "hosts": [parsed.hostname.lower()],
    }}})
    return key


def delete_credential_site(site: str) -> bool:
    """Delete a custom row definition after removing its stored secret."""
    if site in CREDENTIAL_SITES:
        raise ValueError("Built-in credential sites cannot be deleted.")
    if site not in credential_sites():
        raise ValueError(f"Unknown credential site: {site}")
    removed = delete_site_credentials(site)
    save_preferences(_PREFERENCE_KEY, {"custom_sites": {site: None}})
    return removed


def load_site_url(site: str) -> str:
    """Return the configured automation URL; URLs are non-secret preferences."""
    spec = _site(site)
    defaults = {"urls": {key: value["url"] for key, value in credential_sites().items()}}
    saved = load_preferences(_PREFERENCE_KEY, defaults)
    return str((saved.get("urls") or {}).get(site) or spec["url"]).strip()


def load_site_label(site: str) -> str:
    """Return the editable display name for a credential row."""
    spec = _site(site)
    defaults = {"labels": {key: value["label"] for key, value in credential_sites().items()}}
    saved = load_preferences(_PREFERENCE_KEY, defaults)
    return str((saved.get("labels") or {}).get(site) or spec["label"]).strip()


def save_site_url(site: str, url: str) -> str:
    """Validate and persist the URL associated with an automation credential."""
    _site(site)
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("A valid HTTPS URL is required.")
    save_preferences(_PREFERENCE_KEY, {"urls": {site: url}})
    return url


def save_site_label(site: str, label: str) -> str:
    """Persist a non-empty display name for an automation credential."""
    _site(site)
    label = (label or "").strip()
    if not label:
        raise ValueError("A credential name is required.")
    save_preferences(_PREFERENCE_KEY, {"labels": {site: label}})
    return label


def save_site_credentials(site: str, username: str, password: str) -> None:
    """Save a generic credential in the current Windows user's vault."""
    if os.name != "nt":
        raise RuntimeError("Windows Credential Manager is only available on Windows.")
    username = (username or "").strip()
    if not username or not password:
        raise ValueError("Both username and password are required.")

    import win32cred

    win32cred.CredWrite(
        {
            "Type": win32cred.CRED_TYPE_GENERIC,
            "TargetName": _site(site)["target"],
            "UserName": username,
            "CredentialBlob": password,
            "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            "Comment": "VCE Ops Platform Windchill Edge automation",
        },
        0,
    )


def save_credentials(username: str, password: str) -> None:
    save_site_credentials("windchill", username, password)


def load_site_credentials(site: str) -> tuple[str, str] | None:
    """Return ``(username, password)`` from the current user's vault."""
    if os.name != "nt":
        return None
    try:
        import pywintypes
        import win32cred

        value = win32cred.CredRead(
            _site(site)["target"],
            win32cred.CRED_TYPE_GENERIC,
            0,
        )
    except ImportError:
        return None
    except pywintypes.error as exc:
        # ERROR_NOT_FOUND: the user has not completed the one-time setup yet.
        if getattr(exc, "winerror", None) == 1168:
            return None
        raise

    password = value.get("CredentialBlob", "")
    if isinstance(password, bytes):
        password = password.decode("utf-16-le").rstrip("\x00")
    username = str(value.get("UserName") or "").strip()
    return (username, str(password)) if username and password else None


def load_credentials() -> tuple[str, str] | None:
    return load_site_credentials("windchill")


def delete_site_credentials(site: str) -> bool:
    """Delete the saved credential; return False when none was stored."""
    if os.name != "nt":
        return False
    import pywintypes
    import win32cred

    try:
        win32cred.CredDelete(_site(site)["target"], win32cred.CRED_TYPE_GENERIC, 0)
        return True
    except pywintypes.error as exc:
        if getattr(exc, "winerror", None) == 1168:
            return False
        raise


def delete_credentials() -> bool:
    return delete_site_credentials("windchill")


def credential_statuses() -> list[dict]:
    """Return safe UI metadata; password values are never included."""
    statuses = []
    for key, spec in credential_sites().items():
        value = load_site_credentials(key)
        statuses.append({
            "key": key,
            "label": load_site_label(key),
            "hosts": list(spec["hosts"]),
            "url": load_site_url(key),
            "configured": value is not None,
            "username": value[0] if value else "",
            "username_label": spec.get("username_label", "Username"),
            "custom": key not in CREDENTIAL_SITES,
        })
    return statuses


def sign_in_if_needed(driver) -> bool:
    """Fill and submit a visible saved-credential HTML login form when possible.

    Returns True only when a form was submitted. Browser-native HTTP auth,
    MFA and CAPTCHA prompts remain interactive by design. Password-only SSO
    pages are supported because PTC carries the prefilled username separately.
    """
    hostname = (urlparse(driver.current_url or "").hostname or "").lower()
    site = next(
        (
            key
            for key, spec in credential_sites().items()
            if hostname
            and hostname in {
                *(str(host).lower() for host in spec.get("hosts", ())),
                (urlparse(load_site_url(key)).hostname or "").lower(),
            }
        ),
        None,
    )
    if site is None:
        return False

    credentials = load_site_credentials(site)
    if credentials is None:
        return False

    username, password = credentials
    password_fields = driver.find_elements("css selector", "input[type='password']")
    password_field = next((field for field in password_fields if field.is_displayed()), None)
    # An authenticated Windchill application page contains many ordinary text
    # inputs (global search, notebook/table filters, user lookup, and so on).
    # Treating the first one as a username field writes the saved Windows-vault
    # username into the page and the Enter fallback then performs that search.
    # Windchill's HTML credential page always exposes a password input; its
    # browser-native HTTP challenge is handled separately below.
    if site == "windchill" and password_field is None:
        return False
    username_selectors = (
        "input[autocomplete='username']",
        "input[type='email']",
        "input[name*='user' i]",
        "input[id*='user' i]",
        "input[type='text']",
    )
    username_field = None
    # PTC's password step displays the already-selected username separately.
    # Do not clear a read-only/hidden username-like control on that page.
    if not (hostname == "sso.ptc.com" and password_field is not None):
        for selector in username_selectors:
            username_field = next(
                (field for field in driver.find_elements("css selector", selector)
                 if field.is_displayed()),
                None,
            )
            if username_field is not None:
                break
    if username_field is None and password_field is None:
        return False

    def replace_value(field, value: str) -> None:
        """Replace autofill, then enter text through real WebDriver key events.

        PTC's SSO page and Edge password autofill can race with WebDriver's
        ordinary ``clear``/``send_keys`` sequence.  PTC also distinguishes a
        keyboard-entered password from a value assigned only through
        JavaScript.  Clear the browser-managed value and suppress autofill in
        JavaScript, but use WebDriver keystrokes for the credential itself.
        The equality check deliberately never logs the secret.
        """
        driver.execute_script(
            "const el = arguments[0];"
            "el.setAttribute('autocomplete', 'new-password');"
            "const setter = Object.getOwnPropertyDescriptor("
            "HTMLInputElement.prototype, 'value').set;"
            "setter.call(el, '');"
            "el.dispatchEvent(new Event('input', {bubbles: true}));"
            "el.dispatchEvent(new Event('change', {bubbles: true}));",
            field,
        )
        field.click()
        field.send_keys(value)
        if (field.get_attribute("value") or "") != value:
            raise RuntimeError("The login form did not accept the saved credential value.")

    if username_field is not None:
        replace_value(username_field, username)
    if password_field is not None:
        replace_value(password_field, password)

    submit = next(
        (button for button in driver.find_elements(
            "css selector", "button[type='submit'], input[type='submit']"
        ) if button.is_displayed()),
        None,
    )
    if submit is not None:
        if site == "ptc":
            # eSupport may target the SSO handoff at a new tab. Keep the
            # username and password stages in the launch tab so Selenium does
            # not remain attached to the now-idle return page.
            driver.execute_script(
                "arguments[0].removeAttribute('formtarget');"
                "if (arguments[0].form) arguments[0].form.target = '_self';",
                submit,
            )
        submit.click()
    else:
        from selenium.webdriver.common.keys import Keys

        (password_field or username_field).send_keys(Keys.ENTER)
    return True


def authenticate_http_challenge(
    debug_port: int,
    timeout: float = 12,
    navigate_url: str | None = None,
) -> bool:
    """Answer Windchill's browser-native HTTP authentication challenge.

    The DevTools Fetch domain is enabled only on a Windchill page target and
    disabled again before returning. Credentials are provided only after an
    auth challenge whose request hostname exactly matches ``WINDCHILL_HOST``.
    """
    requested_host = (urlparse(navigate_url).hostname or "").lower() if navigate_url else ""
    site = "windchill"
    if requested_host:
        sites = credential_sites()
        builtin_hosts = {
            str(host).lower()
            for host in sites.get("windchill", {}).get("hosts", ())
        }
        exact = [
            key for key in sites
            if (urlparse(load_site_url(key)).hostname or "").lower() == requested_host
            and load_site_credentials(key) is not None
        ]
        matching = [
            key for key, spec in sites.items()
            if requested_host in {str(host).lower() for host in spec.get("hosts", ())}
            and load_site_credentials(key) is not None
        ]
        if requested_host in builtin_hosts and load_site_credentials("windchill") is not None:
            site = "windchill"
        elif exact:
            # Prefer a host-specific Admin Preferences row (for example,
            # Windchill-Test) over the generic built-in Windchill row.
            site = next((key for key in exact if key != "windchill"), exact[0])
        elif matching:
            site = matching[0]

    credentials = (
        load_site_credentials(site) if requested_host else load_credentials()
    )
    if credentials is None:
        return False

    windchill_url = load_site_url(site)
    windchill_host = requested_host or (urlparse(windchill_url).hostname or "").lower()
    if not windchill_host:
        return False

    username, password = credentials
    with urllib.request.urlopen(
        f"http://127.0.0.1:{int(debug_port)}/json/list", timeout=2
    ) as response:
        targets = json.load(response)
    target = next(
        (
            item for item in targets
            if item.get("type") == "page"
            and urlparse(item.get("url", "")).hostname == windchill_host
            and item.get("webSocketDebuggerUrl")
        ),
        None,
    )
    # A fresh tracker browser deliberately starts at about:blank so Fetch can
    # own the authentication challenge before the first Windchill request.
    # Prefer an existing Windchill target for compatibility with an already
    # running browser, otherwise attach to the sole fresh page target.
    if target is None and navigate_url:
        target = next(
            (
                item for item in targets
                if item.get("type") == "page" and item.get("webSocketDebuggerUrl")
            ),
            None,
        )
    if target is None:
        return False

    import websocket

    connection = websocket.create_connection(
        target["webSocketDebuggerUrl"], timeout=1, suppress_origin=True
    )
    command_id = 0

    def send(method: str, params: dict | None = None) -> int:
        nonlocal command_id
        command_id += 1
        connection.send(json.dumps({
            "id": command_id,
            "method": method,
            "params": params or {},
        }))
        return command_id

    submitted = False
    challenged_requests = set()
    try:
        send("Fetch.enable", {
            "patterns": [{"urlPattern": f"https://{windchill_host}/*"}],
            "handleAuthRequests": True,
        })
        send("Page.enable")
        if navigate_url:
            if (urlparse(navigate_url).hostname or "").lower() != windchill_host:
                return False
            navigation_command_id = send("Page.navigate", {"url": navigate_url})
        else:
            navigation_command_id = send("Page.reload", {"ignoreCache": True})
        navigation_acknowledged = False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                message = json.loads(connection.recv())
            except websocket.WebSocketTimeoutException:
                continue
            method = message.get("method")
            params = message.get("params", {})
            if message.get("id") == navigation_command_id:
                if message.get("error"):
                    raise RuntimeError(
                        f"Windchill navigation failed: {message['error'].get('message', 'unknown error')}"
                    )
                error_text = message.get("result", {}).get("errorText")
                if error_text:
                    raise RuntimeError(f"Windchill navigation failed: {error_text}")
                navigation_acknowledged = True
            if method == "Fetch.authRequired":
                request_url = params.get("request", {}).get("url", "")
                if urlparse(request_url).hostname == windchill_host:
                    request_id = params["requestId"]
                    if request_id not in challenged_requests:
                        challenged_requests.add(request_id)
                        response = {
                            "response": "ProvideCredentials",
                            "username": username,
                            "password": password,
                        }
                        submitted = True
                    else:
                        # A repeat challenge for the same request means the
                        # saved credential was rejected. Cancel before Chromium
                        # can fall back to its native credential dialog.
                        response = {"response": "CancelAuth"}
                else:
                    response = {"response": "Default"}
                send("Fetch.continueWithAuth", {
                    "requestId": params["requestId"],
                    "authChallengeResponse": response,
                })
                if response["response"] == "CancelAuth":
                    raise RuntimeError(
                        "Windchill rejected the saved automation credentials. "
                        "Update the Windchill entry under Admin > Credentials."
                    )
            elif method == "Fetch.requestPaused":
                send("Fetch.continueRequest", {"requestId": params["requestId"]})
            elif method == "Page.loadEventFired" and navigation_acknowledged:
                # Ignore a stale about:blank load event that was queued before
                # Page.navigate was acknowledged. Only the acknowledged
                # Windchill navigation can establish authentication readiness.
                return True
        if submitted:
            raise RuntimeError(
                "Windchill authentication did not complete after the saved "
                "credentials were submitted. Update the Windchill entry "
                "under Admin > Credentials."
            )
        return False
    finally:
        try:
            send("Fetch.disable")
        except Exception:
            pass
        connection.close()


def _main() -> int:
    parser = argparse.ArgumentParser(description="Manage the saved Windchill credential.")
    parser.add_argument("action", choices=("set", "status", "delete"))
    parser.add_argument("--username", help="Windchill username (prompted when omitted)")
    args = parser.parse_args()

    if args.action == "set":
        username = args.username or input("Windchill username: ").strip()
        password = getpass.getpass("Windchill password: ")
        save_credentials(username, password)
        print("Windchill credential saved in Windows Credential Manager.")
    elif args.action == "delete":
        print("Windchill credential deleted." if delete_credentials() else "No credential was stored.")
    else:
        print("Credential is configured." if load_credentials() else "Credential is not configured.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())

"""Sign in without a password, e.g. for accounts created with "Sign in with Apple".

Run it and sign in in the browser window that opens. At the end of the sign-in
Bose redirects to bosemusic://auth/callback?code=..., an address that only the Bose
app can open. The script catches that redirect itself, so there is nothing to copy.

    pip install playwright
    playwright install firefox     # or chromium
    python examples/auth_browser.py [--browser firefox|chromium]

Without Playwright, or with --manual, you do it by hand instead: open the printed
URL in a private browser window and sign in. The browser then stays on a blank
page. Open the developer tools, go to the Console and run

    copy(document.forms[0].code.value)

and paste the result into the prompt. The code is longer than a terminal normally
accepts on one line (1024 characters on macOS). Importing readline lifts that
limit; as a fallback, copy the code and press Enter on an empty line to read it
from the clipboard (macOS).
"""
import argparse
import json
import os
import subprocess
import sys
import time
from typing import Optional

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

try:
    import readline  # noqa: F401  (makes input() accept very long lines)
except ImportError:  # e.g. Windows
    pass

from pybose import BoseAuth, BoseAuthError

REDIRECT_PREFIX = "bosemusic://"


def capture_redirect(
    url: str, browser_name: str = "firefox", timeout: float = 300
) -> Optional[str]:
    """Open `url` in a browser window and return the bosemusic:// address it is sent to.

    The window starts without any cookies, like a private window. Returns None if the
    window is closed or the timeout (in seconds) passes before the redirect happens.
    """
    from playwright.sync_api import sync_playwright

    found: list[str] = []

    def check(address: str) -> None:
        if address.startswith(REDIRECT_PREFIX) and not found:
            found.append(address)

    with sync_playwright() as playwright:
        browser = getattr(playwright, browser_name).launch(headless=False)
        try:
            page = browser.new_context().new_page()
            # The browser cannot open the address, so it shows up as the target of the
            # redirect (the Location header), as a request, or as a failed request.
            page.on("request", lambda request: check(request.url))
            page.on("requestfailed", lambda request: check(request.url))
            page.on("response", lambda r: check(r.headers.get("location", "")))
            page.goto(url)

            deadline = time.monotonic() + timeout
            while not found and time.monotonic() < deadline:
                try:
                    page.wait_for_timeout(200)
                except Exception:  # the window was closed
                    break
        finally:
            browser.close()
    return found[0] if found else None


def read_redirect() -> str:
    redirect = input(
        "Paste the code (or press Enter to read it from the clipboard): "
    ).strip()
    if not redirect and sys.platform == "darwin":
        redirect = subprocess.run(
            ["pbpaste"], capture_output=True, text=True, check=False
        ).stdout.strip()
        print(f"Read {len(redirect)} characters from the clipboard.")
    return redirect


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--browser",
        # WebKit is left out: it does not report where the final redirect goes.
        choices=["firefox", "chromium"],
        default="firefox",
        help="Browser Playwright opens (default: %(default)s)",
    )
    parser.add_argument(
        "--manual", action="store_true", help="Copy the redirect address by hand"
    )
    args = parser.parse_args()

    bose_auth = BoseAuth()
    login_url = bose_auth.get_browser_login_url()

    redirect: Optional[str] = None
    if not args.manual:
        try:
            import playwright  # noqa: F401
        except ImportError:
            print("Playwright is not installed, so the redirect has to be copied by hand.")
            print("(pip install playwright && playwright install firefox)\n")
        else:
            print(f"Sign in in the {args.browser} window that opens...")
            try:
                redirect = capture_redirect(login_url, args.browser)
            except Exception as err:  # e.g. the browser is not installed
                summary = str(err).strip().splitlines()[0]
                sys.exit(
                    f"Could not run the browser: {summary}\n"
                    f"Try: playwright install {args.browser}  (or use --manual)"
                )
            if redirect is None:
                sys.exit("The window was closed before the sign-in finished.")

    if redirect is None:
        # Have Bose put the code on a page, where it is easy to copy.
        login_url = bose_auth.get_browser_login_url(form_post=True)
        print("Open this URL in a private browser window and sign in:\n")
        print(login_url)
        print()
        print("Afterwards the page stays blank. Open the developer tools, go to the")
        print("Console and run:  copy(document.forms[0].code.value)")
        print()
        redirect = read_redirect()

    try:
        control_token = bose_auth.finish_browser_login(redirect)
    except BoseAuthError as err:
        sys.exit(f"Sign-in failed: {err}")
    print(
        json.dumps(
            {**control_token, "azure_refresh_token": bose_auth.get_azure_refresh_token()},
            indent=4,
        )
    )


if __name__ == "__main__":
    main()

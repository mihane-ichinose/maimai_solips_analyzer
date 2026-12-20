import os
import re
from pathlib import Path

import requests

if __package__:
    from .fetch_playlog import (
        AuthenticationError,
        TIMEOUT,
        create_session,
        fetch_profile,
    )
else:
    from fetch_playlog import (
        AuthenticationError,
        TIMEOUT,
        create_session,
        fetch_profile,
    )

CARD_LINK_API_URL = "https://solips.app/api/trpc/card.link"


def request_card_cookie(card_number):
    if not re.fullmatch(r"\d{20}", card_number):
        raise ValueError("AIME_CARD_NUMBER must contain exactly 20 digits.")

    session = requests.Session()
    response = session.post(
        CARD_LINK_API_URL,
        params={"batch": "1"},
        json={"0": {"json": card_number}},
        headers={
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://solips.app/",
            "Origin": "https://solips.app",
            "Accept": "application/json",
        },
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()

    if _contains_api_error(payload):
        raise RuntimeError("Solips rejected the AIME card link request.")

    cookie = "; ".join(
        f"{item.name}={item.value}"
        for item in session.cookies
        if item.value
    )
    if not cookie:
        raise RuntimeError(
            "Solips card link succeeded without returning a session cookie."
        )
    return cookie


def _contains_api_error(data):
    if isinstance(data, dict):
        if "error" in data:
            return True
        return any(_contains_api_error(value) for value in data.values())
    if isinstance(data, list):
        return any(_contains_api_error(value) for value in data)
    return False


def get_valid_cookie(current_cookie, card_number):
    current_cookie = current_cookie.strip()
    if current_cookie:
        try:
            fetch_profile(create_session(current_cookie))
        except AuthenticationError:
            pass
        else:
            return current_cookie, False

    refreshed_cookie = request_card_cookie(card_number.strip())
    fetch_profile(create_session(refreshed_cookie))
    return refreshed_cookie, True


def _write_github_env(cookie):
    if "\n" in cookie or "\r" in cookie:
        raise ValueError("Solips returned a cookie with an unsupported newline.")

    env_file = os.environ.get("GITHUB_ENV")
    if env_file:
        print(f"::add-mask::{cookie}")
        with Path(env_file).open("a", encoding="utf-8") as file:
            file.write(f"SOLIPS_COOKIE={cookie}\n")


def _set_github_output(name, value):
    output_file = os.environ.get("GITHUB_OUTPUT")
    if output_file:
        with Path(output_file).open("a", encoding="utf-8") as file:
            file.write(f"{name}={value}\n")


def main():
    cookie, refreshed = get_valid_cookie(
        os.environ.get("SOLIPS_COOKIE", ""),
        os.environ.get("AIME_CARD_NUMBER", ""),
    )
    _write_github_env(cookie)
    _set_github_output("refreshed", str(refreshed).lower())
    print(
        "Solips cookie refreshed."
        if refreshed
        else "Existing Solips cookie is valid."
    )


if __name__ == "__main__":
    main()

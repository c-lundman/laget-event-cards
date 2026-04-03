from __future__ import annotations

from contextlib import contextmanager
import getpass
import json
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://www.laget.se"
LOGIN_PATH = "/Common/Auth/Login"
DEFAULT_STATE_PATH = Path(".local/state/session-cookies.json")


class LagetSession:
    def __init__(self, state_path: Path = DEFAULT_STATE_PATH):
        self.state_path = state_path

    def run_with_context(self, callback, email: str | None = None, password: str | None = None, profiler=None):
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/135.0.0.0 Safari/537.36"
                )
            }
        )
        self.load_cookies(session)

        with profile_phase(profiler, "auth check"):
            logged_in = self.is_logged_in(session)
        if not logged_in:
            with profile_phase(profiler, "login"):
                self.login(session, email=email, password=password)
                self.save_cookies(session)

        with profile_phase(profiler, "scrape"):
            result = callback(session)
        self.save_cookies(session)
        return result

    def is_logged_in(self, session: requests.Session) -> bool:
        for path in ("/", "/MinaSidor", "/MyPages"):
            response = session.get(f"{BASE_URL}{path}", allow_redirects=True)
            if response.status_code != 200:
                continue
            if self.response_looks_authenticated(response.text):
                return True
        return False

    def login(self, session: requests.Session, email: str | None = None, password: str | None = None) -> None:
        email = email or input("Laget.se email: ").strip()
        password = password or getpass.getpass("Laget.se password: ")

        response = session.get(f"{BASE_URL}{LOGIN_PATH}")
        response.raise_for_status()
        login_data = self.build_login_payload(response.text, email=email, password=password)

        post_response = session.post(
            f"{BASE_URL}{LOGIN_PATH}",
            data=login_data,
            allow_redirects=True,
        )
        post_response.raise_for_status()

        if not self.is_logged_in(session):
            self.write_auth_diagnostics(session, login_page_html=response.text, post_login_html=post_response.text)
            raise RuntimeError(
                "Login did not produce an authenticated session. "
                "Check .local/debug/auth/ for saved HTML and cookies."
            )

    def build_login_payload(self, html: str, email: str, password: str) -> dict[str, str]:
        soup = BeautifulSoup(html, "html.parser")
        payload: dict[str, str] = {}

        for field in soup.select("form input[name]"):
            name = field.get("name")
            if not name:
                continue
            payload[name] = field.get("value", "")

        payload["Email"] = email
        payload["Password"] = password
        payload["KeepAlive"] = "true"
        return payload

    def response_shows_login_form(self, html: str) -> bool:
        soup = BeautifulSoup(html, "html.parser")
        if soup.select_one('form[action*="/Common/Auth/Login"]'):
            return True
        return bool(soup.select_one('input[name="Email"]') and soup.select_one('input[name="Password"]'))

    def response_looks_authenticated(self, html: str) -> bool:
        if self.response_shows_login_form(html):
            return False
        soup = BeautifulSoup(html, "html.parser")
        authenticated_markers = [
            'a[href*="/User/Settings"]',
            'a[href*="/User/Children"]',
            'a[href*="/Common/Auth/Logout"]',
            'a[href*="/User/Logout"]',
        ]
        if any(soup.select(selector) for selector in authenticated_markers):
            return True
        text = soup.get_text(" ", strip=True)
        return "Mina sidor" in text or "Mina barn" in text

    def write_auth_diagnostics(
        self,
        session: requests.Session,
        login_page_html: str,
        post_login_html: str,
    ) -> None:
        debug_dir = Path(".local/debug/auth")
        debug_dir.mkdir(parents=True, exist_ok=True)
        (debug_dir / "login-page.html").write_text(login_page_html, encoding="utf-8")
        (debug_dir / "post-login.html").write_text(post_login_html, encoding="utf-8")
        save_json(debug_dir / "cookies.json", requests.utils.dict_from_cookiejar(session.cookies))

    def load_cookies(self, session: requests.Session) -> None:
        if not self.state_path.exists():
            return
        payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        session.cookies = requests.utils.cookiejar_from_dict(payload)

    def save_cookies(self, session: requests.Session) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = requests.utils.dict_from_cookiejar(session.cookies)
        self.state_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def save_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


@contextmanager
def profile_phase(profiler, name: str):
    if profiler is None:
        yield
        return
    with profiler.phase(name):
        yield

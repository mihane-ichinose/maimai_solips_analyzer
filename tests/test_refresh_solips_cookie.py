import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import refresh_solips_cookie
from scripts.fetch_playlog import AuthenticationError


class RefreshSolipsCookieTests(unittest.TestCase):
    def test_main_refreshes_expired_cookie_using_local_card_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = Path(temp_dir)
            cookie_file = project_dir / ".solips_cookie"
            cookie_file.write_text("session=expired", encoding="utf-8")
            (project_dir / ".aime_card_number").write_text(
                "12345678901234567890",
                encoding="utf-8",
            )
            with (
                patch.object(refresh_solips_cookie, "PROJECT_DIR", project_dir),
                patch.dict(os.environ, {}, clear=True),
                patch.object(
                    refresh_solips_cookie,
                    "create_session",
                    return_value=object(),
                ),
                patch.object(
                    refresh_solips_cookie,
                    "fetch_profile",
                    side_effect=[
                        AuthenticationError("expired"),
                        {"userName": "test"},
                    ],
                ),
                patch.object(
                    refresh_solips_cookie,
                    "request_card_cookie",
                    return_value="session=new",
                ) as request_cookie,
            ):
                refresh_solips_cookie.main()

            request_cookie.assert_called_once_with("12345678901234567890")
            self.assertEqual(
                cookie_file.read_text(encoding="utf-8").strip(),
                "session=new",
            )
            self.assertEqual(cookie_file.stat().st_mode & 0o777, 0o600)

    def test_valid_cookie_is_reused_without_linking_card(self):
        with (
            patch.object(refresh_solips_cookie, "create_session", return_value=object()),
            patch.object(refresh_solips_cookie, "fetch_profile"),
            patch.object(refresh_solips_cookie, "request_card_cookie") as request_cookie,
        ):
            cookie, refreshed = refresh_solips_cookie.get_valid_cookie(
                "  session=valid  ",
                "",
            )

        self.assertEqual(cookie, "session=valid")
        self.assertFalse(refreshed)
        request_cookie.assert_not_called()

    def test_expired_cookie_is_refreshed_from_aime_card(self):
        with (
            patch.object(refresh_solips_cookie, "create_session", return_value=object()),
            patch.object(
                refresh_solips_cookie,
                "fetch_profile",
                side_effect=[
                    AuthenticationError("expired"),
                    {"userName": "test"},
                ],
            ),
            patch.object(
                refresh_solips_cookie,
                "request_card_cookie",
                return_value="session=new",
            ) as request_cookie,
        ):
            cookie, refreshed = refresh_solips_cookie.get_valid_cookie(
                "session=expired",
                "12345678901234567890",
            )

        self.assertEqual(cookie, "session=new")
        self.assertTrue(refreshed)
        request_cookie.assert_called_once_with("12345678901234567890")

    def test_card_link_sends_expected_payload_and_reads_returned_cookie(self):
        class FakeCookie:
            name = "session"
            value = "new-value"

        class FakeSession:
            cookies = [FakeCookie()]

            def post(self, url, **kwargs):
                self.request = (url, kwargs)
                return FakeResponse()

        class FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return [{"result": {"data": {"json": True}}}]

        session = FakeSession()
        with patch.object(
            refresh_solips_cookie.requests,
            "Session",
            return_value=session,
        ):
            cookie = refresh_solips_cookie.request_card_cookie(
                "12345678901234567890"
            )

        self.assertEqual(cookie, "session=new-value")
        url, request = session.request
        self.assertEqual(
            url,
            "https://solips.app/api/trpc/card.link",
        )
        self.assertEqual(request["params"], {"batch": "1"})
        self.assertEqual(
            request["json"],
            {"0": {"json": "12345678901234567890"}},
        )

    def test_invalid_card_number_is_rejected_before_request(self):
        with patch.object(refresh_solips_cookie.requests, "Session") as session:
            with self.assertRaisesRegex(ValueError, "exactly 20 digits"):
                refresh_solips_cookie.request_card_cookie("123")

        session.assert_not_called()


if __name__ == "__main__":
    unittest.main()

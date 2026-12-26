import contextlib
import io
import sys
import unittest
from unittest.mock import patch

import check_courts


class RenderReportTests(unittest.TestCase):
    def test_report_includes_all_sessions_and_filters_boundaries(self):
        sessions = [
            ("2026-12-27", "Court 1", 17 * 60 + 29, 18 * 60 + 29, 60, 10),
            ("2026-12-27", "Court 2", 17 * 60 + 30, 18 * 60 + 29, 59, 10),
            ("2026-12-27", "Court 3", 17 * 60 + 30, 18 * 60 + 30, 60, 10),
            ("2026-12-27", "Court 4", 19 * 60 + 30, 20 * 60 + 30, 60, 10),
            ("2026-12-27", "Court 5", 19 * 60 + 31, 20 * 60 + 31, 60, 10),
        ]

        report = check_courts.render_report(sessions)
        all_sessions, matching = report.split(
            "Sessions at least 1 hour long starting between 5:30pm and 7:30pm:\n"
        )

        self.assertIn("Court 1", all_sessions)
        self.assertIn("Court 5", all_sessions)
        self.assertIn("Court 3", matching)
        self.assertIn("Court 4", matching)
        self.assertNotIn("Court 1", matching)
        self.assertNotIn("Court 2", matching)
        self.assertNotIn("Court 5", matching)

    def test_empty_report_is_rendered(self):
        self.assertEqual(
            check_courts.render_report([]),
            "No bookable sessions found.",
        )


class EmailDeliveryTests(unittest.TestCase):
    def test_email_uses_requested_recipients_and_report(self):
        with patch("check_courts.subprocess.run") as run:
            check_courts.send_report_email("subject", "report body")

        command = run.call_args.args[0]
        self.assertEqual(command[:3], ["osascript", "-", "gaosa121@gmail.com"])
        self.assertEqual(command[3:], [
            "david_liu_92@yahoo.com.au",
            "subject",
            "report body",
        ])
        script = run.call_args.kwargs["input"]
        self.assertIn('tell application "Mail"', script)
        self.assertIn("address:toAddress", script)
        self.assertNotIn("address:mailTo", script)
        self.assertIn("send", script)

    def test_mail_failure_is_reported(self):
        failure = check_courts.subprocess.CalledProcessError(
            1, ["osascript"], stderr="Mail is not configured"
        )
        with patch("check_courts.subprocess.run", side_effect=failure):
            with self.assertRaisesRegex(RuntimeError, "Mail is not configured"):
                check_courts.send_report_email("subject", "report body")

    def test_no_email_option_skips_delivery(self):
        with (
            patch.object(sys, "argv", ["check_courts.py", "--days", "1", "--no-email"]),
            patch("check_courts.fetch_sessions", return_value={"Resources": []}),
            patch("check_courts.send_report_email") as send,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            check_courts.main()

        send.assert_not_called()
        self.assertEqual(output.getvalue().strip(), "No bookable sessions found.")

    def test_successful_run_sends_even_when_no_slots_are_available(self):
        with (
            patch.object(sys, "argv", ["check_courts.py", "--days", "1"]),
            patch("check_courts.fetch_sessions", return_value={"Resources": []}),
            patch("check_courts.send_report_email") as send,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            check_courts.main()

        send.assert_called_once()
        self.assertIn("No bookable sessions found.", send.call_args.args[1])


if __name__ == "__main__":
    unittest.main()

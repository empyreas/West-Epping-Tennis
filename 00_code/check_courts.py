#!/usr/bin/env python3
"""Fetch and list available tennis court sessions."""

import argparse
import json
import subprocess
from datetime import date, datetime, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo


VENUE = "WestEppingParkTennisCourts"
RESOURCE_IDS = (
    "f26fdb33-4a4a-4646-a453-0b1406035424",
    "ddf4cbab-03d4-471f-8195-9a53778d30e3",
)
API_URL = f"https://play.tennis.com.au/v0/VenueBooking/{VENUE}/GetVenueSessions"
BOOKING_URL = f"https://play.tennis.com.au/{VENUE}/Booking/bookbycourt"
MIN_DURATION_MINUTES = 60
EARLIEST_START_MINUTES = 17 * 60 + 30
LATEST_START_MINUTES = 19 * 60 + 30
EMAIL_TO = "gaosa121@gmail.com"
EMAIL_CC = "david_liu_92@yahoo.com.au"


def format_time(minutes):
    """Format minutes after midnight as HH:MM."""
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}"


def format_duration(minutes):
    """Format a session's elapsed duration."""
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours}h {minutes:02d}m"
    if hours:
        return f"{hours}h"
    return f"{minutes} min"


def available_sessions(response):
    """Yield date, court, times, duration, and cost for bookable sessions."""
    resources = response.get("Resources")
    if not isinstance(resources, list):
        raise ValueError("Response must contain a Resources list.")

    for resource in resources:
        if not isinstance(resource, dict):
            continue
        court = resource.get("Name", "Unknown court")
        for day in resource.get("Days", []):
            if not isinstance(day, dict):
                continue
            raw_date = day.get("Date")
            if not isinstance(raw_date, str):
                continue
            session_date = date.fromisoformat(raw_date[:10]).isoformat()

            for session in day.get("Sessions", []):
                if not isinstance(session, dict):
                    continue
                cost = session.get("Cost")
                if isinstance(cost, bool) or not isinstance(cost, (int, float)):
                    continue
                start = session.get("StartTime")
                end = session.get("EndTime")
                if not all(
                    isinstance(value, int) and not isinstance(value, bool)
                    for value in (start, end)
                ):
                    continue
                if end <= start:
                    continue

                yield (
                    session_date,
                    court,
                    start,
                    end,
                    end - start,
                    cost,
                )


def fetch_sessions(resource_id, start_date, end_date):
    """Fetch one court's sessions for an inclusive date range."""
    query = urlencode(
        {
            "resourceID": resource_id,
            "startDate": start_date.isoformat(),
            "endDate": end_date.isoformat(),
            "roleId": "",
            "_": int(datetime.now().timestamp() * 1000),
        }
    )
    try:
        result = subprocess.run(
            [
                "curl",
                "--silent",
                "--show-error",
                "--fail",
                "--compressed",
                "--max-time",
                "30",
                "--header",
                "User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "--header",
                f"Referer: {BOOKING_URL}",
                "--header",
                "X-Requested-With: XMLHttpRequest",
                f"{API_URL}?{query}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=35,
        )
    except FileNotFoundError as error:
        raise RuntimeError("curl is required but was not found.") from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Venue request timed out.") from error
    except subprocess.CalledProcessError as error:
        detail = error.stderr.strip() or f"curl exited with status {error.returncode}"
        raise RuntimeError(f"Venue request failed: {detail}") from error
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("Venue response was not valid JSON.") from error


def format_sessions(sessions):
    """Format sessions in the standard table format."""
    lines = ["Date       Court    Start  End    Duration  Cost"]
    for session_date, court, start, end, duration, cost in sessions:
        lines.append(
            f"{session_date}  {court:<8} {format_time(start)}  {format_time(end)}  "
            f"{format_duration(duration):>9}  ${cost:.2f}"
        )
    return "\n".join(lines)


def render_report(sessions):
    """Render all bookable sessions and the separately filtered sessions."""
    if not sessions:
        return "No bookable sessions found."

    matching_sessions = [
        session
        for session in sessions
        if session[4] >= MIN_DURATION_MINUTES
        and EARLIEST_START_MINUTES <= session[2] <= LATEST_START_MINUTES
    ]
    lines = ["All bookable sessions:", format_sessions(sessions), ""]
    lines.append(
        "Sessions at least 1 hour long starting between 5:30pm and 7:30pm:"
    )
    if matching_sessions:
        lines.append(format_sessions(matching_sessions))
    else:
        lines.append("No sessions match these filters.")
    return "\n".join(lines)


def send_report_email(subject, body):
    """Send the report through the configured macOS Mail account."""
    script = """on run argv
    set toAddress to item 1 of argv
    set ccAddress to item 2 of argv
    set mailSubject to item 3 of argv
    set mailBody to item 4 of argv
    tell application "Mail"
        set newMessage to make new outgoing message with properties {subject:mailSubject, content:mailBody, visible:false}
        tell newMessage
            make new to recipient at end of to recipients with properties {address:toAddress}
            make new cc recipient at end of cc recipients with properties {address:ccAddress}
            send
        end tell
    end tell
end run
"""
    try:
        subprocess.run(
            ["osascript", "-", EMAIL_TO, EMAIL_CC, subject, body],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
            input=script,
        )
    except FileNotFoundError as error:
        raise RuntimeError("osascript is required to send email on macOS.") from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Sending the availability email timed out.") from error
    except subprocess.CalledProcessError as error:
        detail = error.stderr.strip() or f"osascript exited with status {error.returncode}"
        raise RuntimeError(f"Could not send availability email: {detail}") from error


def main():
    parser = argparse.ArgumentParser(
        description="Fetch and list bookable court sessions from the venue."
    )
    parser.add_argument(
        "--start-date",
        type=date.fromisoformat,
        default=datetime.now(ZoneInfo("Australia/Sydney")).date(),
        help="first date to check (YYYY-MM-DD; defaults to today in Australia/Sydney)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="number of days to check, including the start date (default: 7)",
    )
    parser.add_argument(
        "--no-email",
        action="store_true",
        help="print the report without sending it by email",
    )
    args = parser.parse_args()

    try:
        if args.days < 1:
            raise ValueError("--days must be at least 1.")
        end_date = args.start_date + timedelta(days=args.days - 1)
        sessions = []
        for resource_id in RESOURCE_IDS:
            response = fetch_sessions(resource_id, args.start_date, end_date)
            if not isinstance(response, dict):
                raise RuntimeError("Venue response was not a JSON object.")
            sessions.extend(available_sessions(response))
    except (RuntimeError, ValueError, OverflowError) as error:
        parser.error(str(error))

    report = render_report(sessions)
    print(report)
    if not args.no_email:
        subject = f"West Epping Tennis availability: {args.start_date} to {end_date}"
        try:
            send_report_email(subject, report)
        except RuntimeError as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
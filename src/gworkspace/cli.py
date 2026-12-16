import argparse
import sys

from . import __version__
from .auth import AuthError, get_credentials, run_auth
from .drive import CREATE_TYPES, DOWNLOAD_FORMATS
from .utils import DEFAULT_TIMEZONE, resolve_tz


# ── shared --profile flag ──────────────────────────────────────────────────
def _profile_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--profile", required=True,
                   help="Account profile (e.g. personal, work)")
    return p


# ── shared --timezone flag (all calendar subcommands) ──────────────────────
def _tz_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--timezone", default=DEFAULT_TIMEZONE,
                   help="Time zone for printed and entered times: an IANA name (Europe/Moscow) or a UTC "
                        f"offset (+3, -4, +05:00, UTC+5). Default: {DEFAULT_TIMEZONE} (UTC+3), "
                        "whatever the host time zone is")
    return p


def _check_tz(args) -> str:
    """Validate --timezone before any Google call; exit 2 with an error that names a bad value."""
    try:
        resolve_tz(args.timezone)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)
    return args.timezone


# ── subcommand handlers ────────────────────────────────────────────────────
def cmd_auth(args):
    run_auth(args.profile, port=args.port, open_browser=not args.no_browser,
             login_hint=args.login_hint)


def cmd_whoami(args):
    from googleapiclient.discovery import build
    creds = get_credentials(args.profile, required=("gmail",))
    svc = build("gmail", "v1", credentials=creds)
    profile = svc.users().getProfile(userId="me").execute()
    print(f"Profile : {args.profile}")
    print(f"Email   : {profile.get('emailAddress')}")


# Gmail
def cmd_gmail_list(args):
    from .gmail import gmail_list
    creds = get_credentials(args.profile, required=("gmail",))
    gmail_list(creds, query=args.query, count=args.count)


def cmd_gmail_read(args):
    from .gmail import gmail_read
    creds = get_credentials(args.profile, required=("gmail",))
    gmail_read(creds, args.id)


def cmd_gmail_send(args):
    from .gmail import gmail_send
    creds = get_credentials(args.profile, required=("gmail",))
    gmail_send(creds, args.to, args.subject, args.body, attach=args.attach)


def cmd_gmail_attachment(args):
    from .gmail import gmail_attachment
    creds = get_credentials(args.profile, required=("gmail",))
    gmail_attachment(creds, args.id, index=args.index, all_=args.all, out=args.out)


def cmd_gmail_archive_read(args):
    from .gmail import gmail_archive_read
    creds = get_credentials(args.profile, required=("gmail",))
    gmail_archive_read(creds, args.id)


def cmd_gmail_delete(args):
    from .gmail import gmail_delete
    creds = get_credentials(args.profile, required=("gmail",))
    gmail_delete(creds, args.id)


# Zoom
def cmd_zoom_auth(args):
    from .zoom import run_auth
    run_auth(port=args.port, open_browser=not args.no_browser)


def cmd_zoom_check(args):
    from .zoom import ZOOM_CONFIG_FILE, check
    info = check()
    print(f"Config  : {ZOOM_CONFIG_FILE}")
    print(f"Mode    : {info['mode']}")
    if info["mode"] == "static":
        print(f"Link    : {info['join_url']}")
        return
    print(f"Host    : {info['host'] or '(not set - the Google account email of the profile is used)'}")
    print(f"Scopes  : {' '.join(info['scopes']) or '(none)'}")
    if not info["can_create"]:
        print("Error: the app has no scope to create meetings (add meeting:write:meeting; "
              "Server-to-Server apps: meeting:write:meeting:admin).", file=sys.stderr)
        sys.exit(1)
    print("OK: token issued, the app can create meetings.")


# Calendar
def cmd_cal_list(args):
    from .gcalendar import calendar_list
    tz = _check_tz(args)
    creds = get_credentials(args.profile, required=("calendar",))
    calendar_list(creds, date_str=args.date, calendar_id=args.calendar, show_ids=args.ids,
                  show_status=args.status, timezone_name=tz)


def cmd_cal_create(args):
    from .gcalendar import calendar_create
    tz = _check_tz(args)
    # the Zoom path looks up the account email through Gmail
    required = ("calendar", "gmail") if args.conferencing == "zoom" else ("calendar",)
    creds = get_credentials(args.profile, required=required)
    attendees = [e.strip() for e in args.attendees.split(",")] if args.attendees else []
    calendar_create(creds, args.title, args.start, args.end, attendees,
                    description=args.description or "", all_day=args.all_day,
                    conferencing=args.conferencing, timezone_name=tz,
                    zoom_recording=args.zoom_recording)


def cmd_cal_availability(args):
    from .gcalendar import calendar_availability
    tz = _check_tz(args)
    creds = get_credentials(args.profile, required=("calendar",))
    calendar_availability(creds, args.email, date_str=args.date, timezone_name=tz)


def cmd_cal_accept(args):
    from .gcalendar import calendar_accept
    _check_tz(args)
    creds = get_credentials(args.profile, required=("calendar", "gmail"))
    calendar_accept(creds, args.id)


def cmd_cal_decline(args):
    from .gcalendar import calendar_decline
    _check_tz(args)
    creds = get_credentials(args.profile, required=("calendar", "gmail"))
    calendar_decline(creds, args.id)


def cmd_cal_reschedule(args):
    from .gcalendar import calendar_reschedule
    tz = _check_tz(args)
    creds = get_credentials(args.profile, required=("calendar",))
    calendar_reschedule(creds, args.id, args.start, args.end, timezone_name=tz)


def cmd_cal_add_attendee(args):
    from .gcalendar import calendar_add_attendee
    _check_tz(args)
    creds = get_credentials(args.profile, required=("calendar",))
    calendar_add_attendee(creds, args.id, args.email)


def cmd_cal_cancel(args):
    from .gcalendar import calendar_cancel
    _check_tz(args)
    creds = get_credentials(args.profile, required=("calendar",))
    calendar_cancel(creds, args.id)


# People
def cmd_people_search(args):
    from .people import people_search
    creds = get_credentials(args.profile, required=("contacts_read", "directory"))
    people_search(creds, args.query, show_ids=args.ids)


def cmd_people_show(args):
    from .people import people_show
    creds = get_credentials(args.profile, required=("contacts_read",))
    people_show(creds, args.id)


def cmd_people_update(args):
    from .people import ContactEdit, people_update
    try:
        edit = ContactEdit.from_options(
            birthday=args.birthday, clear_birthday=args.clear_birthday,
            given_name=args.given_name, family_name=args.family_name,
            company=args.company, job_title=args.job_title, note=args.note,
            add_emails=args.add_email, remove_emails=args.remove_email,
            add_phones=args.add_phone, remove_phones=args.remove_phone)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)
    creds = get_credentials(args.profile, required=("contacts",))
    people_update(creds, args.id, edit, dry_run=args.dry_run)


# Drive
def cmd_drive_list(args):
    from .drive import drive_list
    creds = get_credentials(args.profile, required=("drive",))
    drive_list(creds, count=args.count, folder=args.folder)


def cmd_drive_search(args):
    from .drive import drive_search
    creds = get_credentials(args.profile, required=("drive",))
    drive_search(creds, args.text, count=args.count)


def cmd_drive_read(args):
    from .drive import drive_read
    creds = get_credentials(args.profile, required=("drive",))
    drive_read(creds, args.file)


def cmd_drive_download(args):
    from .drive import drive_download
    creds = get_credentials(args.profile, required=("drive",))
    drive_download(creds, args.file, out=args.out, fmt=args.format)


def cmd_drive_upload(args):
    from .drive import drive_upload
    creds = get_credentials(args.profile, required=("drive",))
    drive_upload(creds, args.path, folder=args.folder, name=args.name)


def cmd_drive_create(args):
    from .drive import drive_create
    creds = get_credentials(args.profile, required=("drive",))
    drive_create(creds, args.name, args.type, folder=args.folder, from_file=args.from_file)


# ── parser ─────────────────────────────────────────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gworkspace",
        description="Google Workspace CLI — Gmail, Calendar, People, Drive",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    top = parser.add_subparsers(dest="command", metavar="COMMAND")
    top.required = True

    # auth / whoami
    p = top.add_parser("auth", parents=[_profile_parser()],
                       help="Authenticate a profile (browser consent; see --no-browser for headless machines)")
    p.add_argument("--port", type=int, default=0,
                   help="Fixed loopback port for the OAuth callback (default: random). "
                        "Headless: pick one and forward it with `ssh -N -L PORT:127.0.0.1:PORT host`")
    p.add_argument("--no-browser", action="store_true",
                   help="Do not open a browser; print the consent URL to open elsewhere")
    p.add_argument("--login-hint", default=None,
                   help="Email to preselect on the Google account chooser")
    p.set_defaults(func=cmd_auth)

    p = top.add_parser("whoami", parents=[_profile_parser()], help="Print authenticated account")
    p.set_defaults(func=cmd_whoami)

    # ── gmail ──────────────────────────────────────────────────────────────
    gmail = top.add_parser("gmail", help="Gmail commands")
    gmail_sub = gmail.add_subparsers(dest="gmail_cmd", metavar="SUBCOMMAND")
    gmail_sub.required = True

    p = gmail_sub.add_parser("list", parents=[_profile_parser()], help="List emails")
    p.add_argument("--query", "-q", default="in:inbox", help="Gmail search query")
    p.add_argument("--count", "-n", type=int, default=10, help="Number of results")
    p.set_defaults(func=cmd_gmail_list)

    p = gmail_sub.add_parser("read", parents=[_profile_parser()], help="Read an email")
    p.add_argument("id", help="Message ID")
    p.set_defaults(func=cmd_gmail_read)

    p = gmail_sub.add_parser("send", parents=[_profile_parser()], help="Send an email")
    p.add_argument("--to", required=True, help="Recipient email")
    p.add_argument("--subject", required=True, help="Subject")
    p.add_argument("--body", required=True, help="Body text")
    p.add_argument("--attach", action="append", default=[], metavar="PATH",
                   help="File to attach; repeat for several (25 MB in total)")
    p.set_defaults(func=cmd_gmail_send)

    p = gmail_sub.add_parser("attachment", parents=[_profile_parser()],
                             help="Save attachments of an email (indices as listed by `read`)")
    p.add_argument("id", help="Message ID")
    p.add_argument("index", type=int, nargs="?", default=None, help="Attachment number from `read`")
    p.add_argument("--all", action="store_true", help="Save every attachment")
    p.add_argument("--out", "-o", default=None,
                   help="Target directory, or file name for one attachment (default: current directory)")
    p.set_defaults(func=cmd_gmail_attachment)

    p = gmail_sub.add_parser("archive-read", parents=[_profile_parser()], help="Mark as read and archive")
    p.add_argument("id", help="Message ID")
    p.set_defaults(func=cmd_gmail_archive_read)

    p = gmail_sub.add_parser("delete", parents=[_profile_parser()], help="Move to trash")
    p.add_argument("id", help="Message ID")
    p.set_defaults(func=cmd_gmail_delete)

    # ── calendar ───────────────────────────────────────────────────────────
    cal = top.add_parser("calendar", help="Calendar commands")
    cal_sub = cal.add_subparsers(dest="cal_cmd", metavar="SUBCOMMAND")
    cal_sub.required = True

    p = cal_sub.add_parser("list", parents=[_profile_parser(), _tz_parser()], help="List events")
    p.add_argument("--date", default="today", help="Date: today, tomorrow, or YYYY-MM-DD")
    p.add_argument("--calendar", default="primary",
                   help="Calendar id or email (default: primary). Requires read access for non-primary.")
    p.add_argument("--ids", action="store_true", help="Show event IDs")
    p.add_argument("--status", action="store_true",
                   help="Show organizer and the calendar owner's RSVP (Accepted: Yes/No/Tentative/Unknown)")
    p.set_defaults(func=cmd_cal_list)

    p = cal_sub.add_parser("create", parents=[_profile_parser(), _tz_parser()], help="Create an event")
    p.add_argument("--title", required=True)
    p.add_argument("--start", required=True,
                   help="ISO datetime (2026-05-02T10:00:00), or a date (2026-05-02) with --all-day")
    p.add_argument("--end", default="",
                   help="ISO datetime; required unless --all-day. With --all-day: last day (inclusive), "
                        "defaults to --start for a single day")
    p.add_argument("--all-day", action="store_true",
                   help="Create an all-day event. --start/--end are dates (YYYY-MM-DD); "
                        "--end is the inclusive last day for multi-day events")
    p.add_argument("--attendees", default="", help="Comma-separated emails")
    p.add_argument("--description", default="", help="Event description")
    p.add_argument("--conferencing", choices=["meet", "zoom", "none"], default="meet",
                   help="Video conferencing to attach (default: meet). "
                        "'zoom' mints the meeting via Zoom API - needs ~/.config/gworkspace/zoom.json (see zoom.py).")
    p.add_argument("--zoom-recording", choices=["none", "cloud", "local"], default="none",
                   help="Zoom automatic recording, only with --conferencing zoom (default: none, "
                        "which also overrides an automatic recording default in the Zoom account)")
    p.set_defaults(func=cmd_cal_create)

    p = cal_sub.add_parser("availability", parents=[_profile_parser(), _tz_parser()], help="Check someone's free/busy")
    p.add_argument("--email", required=True, help="Email to check")
    p.add_argument("--date", default="today")
    p.set_defaults(func=cmd_cal_availability)

    p = cal_sub.add_parser("reschedule", parents=[_profile_parser(), _tz_parser()], help="Change start/end time of an event")
    p.add_argument("id", help="Event ID")
    p.add_argument("--start", required=True, help="New start datetime, e.g. 2026-06-03T14:35:00")
    p.add_argument("--end", required=True, help="New end datetime")
    p.set_defaults(func=cmd_cal_reschedule)

    p = cal_sub.add_parser("accept", parents=[_profile_parser(), _tz_parser()], help="Accept an event invitation")
    p.add_argument("id", help="Event ID")
    p.set_defaults(func=cmd_cal_accept)

    p = cal_sub.add_parser("decline", parents=[_profile_parser(), _tz_parser()], help="Decline an event invitation")
    p.add_argument("id", help="Event ID")
    p.set_defaults(func=cmd_cal_decline)

    p = cal_sub.add_parser("add-attendee", parents=[_profile_parser(), _tz_parser()], help="Add attendee to event")
    p.add_argument("id", help="Event ID")
    p.add_argument("--email", required=True)
    p.set_defaults(func=cmd_cal_add_attendee)

    p = cal_sub.add_parser("cancel", parents=[_profile_parser(), _tz_parser()], help="Cancel (delete) an event you organize")
    p.add_argument("id", help="Event ID")
    p.set_defaults(func=cmd_cal_cancel)

    # ── zoom ───────────────────────────────────────────────────────────────
    zoom = top.add_parser("zoom", help="Zoom setup used by `calendar create --conferencing zoom`")
    zoom_sub = zoom.add_subparsers(dest="zoom_cmd", metavar="SUBCOMMAND")
    zoom_sub.required = True

    p = zoom_sub.add_parser("auth", help="User mode: authorize the Zoom app (browser consent), saves zoom-token.json")
    p.add_argument("--port", type=int, required=True,
                   help="Loopback port of the redirect URL registered in the Zoom app "
                        "(http://127.0.0.1:PORT/callback). Headless: forward it with "
                        "`ssh -N -L PORT:127.0.0.1:PORT host`")
    p.add_argument("--no-browser", action="store_true",
                   help="Do not open a browser; print the consent URL to open elsewhere")
    p.set_defaults(func=cmd_zoom_auth)

    p = zoom_sub.add_parser("check", help="Validate the Zoom setup: obtain a token and show the granted scopes")
    p.set_defaults(func=cmd_zoom_check)

    # ── people ─────────────────────────────────────────────────────────────
    people = top.add_parser("people", help="People / contacts commands")
    people_sub = people.add_subparsers(dest="people_cmd", metavar="SUBCOMMAND")
    people_sub.required = True

    p = people_sub.add_parser("search", parents=[_profile_parser()], help="Search contacts")
    p.add_argument("query", help="Name to search for")
    p.add_argument("--ids", action="store_true",
                   help="Show the contact id of saved contacts (for `people show` and `people update`)")
    p.set_defaults(func=cmd_people_search)

    contact_id_help = "Contact id from `people search --ids` (people/c...)"
    p = people_sub.add_parser("show", parents=[_profile_parser()],
                              help="Show a saved contact: name, emails, phones, birthday, company, note")
    p.add_argument("id", help=contact_id_help)
    p.set_defaults(func=cmd_people_show)

    p = people_sub.add_parser("update", parents=[_profile_parser()],
                              help="Edit a saved contact; only the given fields change")
    p.add_argument("id", help=contact_id_help)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--birthday", default=None, metavar="DATE",
                   help="YYYY-MM-DD, or MM-DD when the year is unknown")
    g.add_argument("--clear-birthday", action="store_true", help="Remove the birthday")
    p.add_argument("--given-name", default=None, help="First name")
    p.add_argument("--family-name", default=None, help="Last name")
    p.add_argument("--company", default=None, help='Company ("" clears it)')
    p.add_argument("--job-title", default=None, help='Job title ("" clears it)')
    p.add_argument("--note", default=None, help='Note, replaces the current one ("" clears it)')
    for flag, what in (("email", "Email"), ("phone", "Phone")):
        p.add_argument(f"--add-{flag}", action="append", default=[], help=f"{what} to add; repeatable")
        p.add_argument(f"--remove-{flag}", action="append", default=[], help=f"{what} to remove; repeatable")
    p.add_argument("--dry-run", action="store_true", help="Print the change, write nothing")
    p.set_defaults(func=cmd_people_update)

    # ── drive ──────────────────────────────────────────────────────────────
    drive = top.add_parser("drive", help="Google Drive commands")
    drive_sub = drive.add_subparsers(dest="drive_cmd", metavar="SUBCOMMAND")
    drive_sub.required = True
    file_help = "File id or Google URL (Docs/Sheets/Slides link, drive.google.com/file/d/..., folder link)"

    p = drive_sub.add_parser("list", parents=[_profile_parser()], help="Recently modified files")
    p.add_argument("--count", "-n", type=int, default=10, help="Number of results")
    p.add_argument("--folder", default=None, help="Only files in this folder (id or URL)")
    p.set_defaults(func=cmd_drive_list)

    p = drive_sub.add_parser("search", parents=[_profile_parser()], help="Search by name and content")
    p.add_argument("text", help="Text to search for")
    p.add_argument("--count", "-n", type=int, default=20, help="Number of results")
    p.set_defaults(func=cmd_drive_search)

    p = drive_sub.add_parser("read", parents=[_profile_parser()],
                             help="Print a file as text (Doc -> Markdown, Sheet -> CSV, Slides -> text, folder -> listing)")
    p.add_argument("file", help=file_help)
    p.set_defaults(func=cmd_drive_read)

    p = drive_sub.add_parser("download", parents=[_profile_parser()], help="Save a file locally")
    p.add_argument("file", help=file_help)
    p.add_argument("--out", "-o", default=None, help="Target path or directory (default: the file name)")
    p.add_argument("--format", "-f", default=None, choices=sorted(DOWNLOAD_FORMATS),
                   help="Export format for Google Docs/Sheets/Slides (default: docx/xlsx/pptx)")
    p.set_defaults(func=cmd_drive_download)

    p = drive_sub.add_parser("upload", parents=[_profile_parser()], help="Upload a local file as is")
    p.add_argument("path", help="Local file")
    p.add_argument("--folder", default=None, help="Destination folder (id or URL); default: My Drive root")
    p.add_argument("--name", default=None, help="Name in Drive (default: the local file name)")
    p.set_defaults(func=cmd_drive_upload)

    p = drive_sub.add_parser("create", parents=[_profile_parser()],
                             help="Create a folder, a Google Doc or a Google Sheet")
    p.add_argument("--name", required=True, help="Name of the new item")
    p.add_argument("--type", required=True, choices=sorted(CREATE_TYPES), help="folder, doc or sheet")
    p.add_argument("--folder", default=None, help="Parent folder (id or URL); default: My Drive root")
    p.add_argument("--from-file", default=None,
                   help="Convert a local file into the Doc (md/txt/html/docx) or Sheet (csv/tsv/xlsx)")
    p.set_defaults(func=cmd_drive_create)

    return parser


# ── entry point ────────────────────────────────────────────────────────────
def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except KeyboardInterrupt:
        sys.exit(130)
    except (AuthError, FileNotFoundError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

import copy
import re
from dataclasses import dataclass
from datetime import date

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

CONTACT_FIELDS = "metadata,names,emailAddresses,phoneNumbers,birthdays,organizations,biographies"
NONE = "(none)"

_BIRTHDAY_RE = re.compile(r"(?:([0-9]{4})-)?([0-9]{2})-([0-9]{2})")
_ID_RE = re.compile(r"(?:people/)?(\w+)")


# ── search ─────────────────────────────────────────────────────────────────
def _display_name(person) -> str:
    names = person.get("names", [])
    return names[0].get("displayName", "") if names else ""


def _values(person, field) -> list[str]:
    return [e["value"] for e in person.get(field, []) if e.get("value")]


def _search_directory(svc, query: str) -> list[dict]:
    try:
        return svc.people().searchDirectoryPeople(
            query=query,
            readMask="names,emailAddresses",
            sources=["DIRECTORY_SOURCE_TYPE_DOMAIN_PROFILE",
                     "DIRECTORY_SOURCE_TYPE_DOMAIN_CONTACT"],
            pageSize=10,
        ).execute().get("people", [])
    except HttpError as e:
        # a consumer account (gmail.com) has no directory: 400 "Must be a G Suite domain user."
        if e.resp.status == 400 and b"domain user" in (e.content or b""):
            return []
        raise


def people_search(creds, query: str, show_ids: bool = False):
    svc = build("people", "v1", credentials=creds)

    # Prime contacts cache — searchContacts requires this before it returns results.
    svc.people().searchContacts(query="", readMask="names,emailAddresses").execute()

    contacts = svc.people().searchContacts(
        query=query,
        readMask="names,emailAddresses,phoneNumbers",
        pageSize=10,
    ).execute().get("results", [])

    directory = _search_directory(svc, query)

    lines = []
    seen = set()
    for c in contacts:
        person = c.get("person", {})
        name = _display_name(person)
        suffix = f"  {person.get('resourceName', '')}" if show_ids else ""
        emails = _values(person, "emailAddresses")
        for email in emails:
            # with ids, two saved contacts that share an email must both be visible
            if show_ids or email not in seen:
                seen.add(email)
                lines.append(f"{name} — {email}  [contact]{suffix}")
        if not emails:
            phone = next(iter(_values(person, "phoneNumbers")), None)
            lines.append((f"{name} — {phone}" if phone else name) + f"  [contact]{suffix}")
    for p in directory:
        for email in _values(p, "emailAddresses"):
            if email not in seen:
                seen.add(email)
                lines.append(f"{_display_name(p)} — {email}  [directory]")

    if not lines:
        print(f"No people found for '{query}'.")
        return
    for line in lines:
        print(line)


# ── edit options ───────────────────────────────────────────────────────────
def parse_birthday(value: str) -> dict:
    """`YYYY-MM-DD` or `MM-DD` -> a People API date; without a year the `year` key is absent."""
    m = _BIRTHDAY_RE.fullmatch(value.strip())
    if not m:
        raise ValueError(f"Bad birthday {value!r}: use YYYY-MM-DD, or MM-DD when the year is unknown")
    year, month, day = (int(g) if g else None for g in m.groups())
    try:
        parsed = date(2000 if year is None else year, month, day)  # 2000: a leap year, 02-29 is valid
    except ValueError:
        raise ValueError(f"Bad birthday {value!r}: there is no such date") from None
    if year is None:
        return {"month": month, "day": day}
    if parsed > date.today():
        raise ValueError(f"Bad birthday {value!r}: the date is in the future")
    return {"year": year, "month": month, "day": day}


def _digits(phone: str) -> str:
    return "".join(ch for ch in phone if ch.isdigit())


@dataclass
class ContactEdit:
    """Validated options of `people update`. None = leave the field alone, "" = clear it."""

    birthday: dict | None = None
    clear_birthday: bool = False
    given_name: str | None = None
    family_name: str | None = None
    company: str | None = None
    job_title: str | None = None
    note: str | None = None
    add_emails: tuple = ()
    remove_emails: tuple = ()
    add_phones: tuple = ()
    remove_phones: tuple = ()

    @classmethod
    def from_options(cls, birthday: str | None = None, **options) -> "ContactEdit":
        """Build from raw CLI values; raises ValueError that names a bad one."""
        options = {k: v.strip() if isinstance(v, str) else v for k, v in options.items()}
        for key in ("add_emails", "remove_emails", "add_phones", "remove_phones"):
            options[key] = tuple(v.strip() for v in options.get(key) or ())
        edit = cls(birthday=None if birthday is None else parse_birthday(birthday), **options)
        if edit.birthday and edit.clear_birthday:
            raise ValueError("use either --birthday or --clear-birthday")
        if edit == cls():
            raise ValueError("nothing to update: give at least one field option, e.g. --birthday 1990-03-14")
        for flag, value in (("--given-name", edit.given_name), ("--family-name", edit.family_name)):
            if value == "":
                raise ValueError(f"{flag} must not be empty")
        for email in edit.add_emails + edit.remove_emails:
            if "@" not in email:
                raise ValueError(f"Bad email {email!r}")
        for phone in edit.add_phones + edit.remove_phones:
            if not _digits(phone):
                raise ValueError(f"Bad phone {phone!r}")
        return edit


# ── reading and formatting one contact ─────────────────────────────────────
def _fmt_birthday(person) -> str:
    for b in person.get("birthdays", []):
        d = b.get("date") or {}
        year, month, day = d.get("year"), d.get("month"), d.get("day")
        parts = [f"{year:04d}"] if year else []
        if month:
            parts.append(f"{month:02d}")
            if day:
                parts.append(f"{day:02d}")
        if parts:
            return "-".join(parts)
        if b.get("text"):
            return b["text"]
    return ""


def _first(person, field, key) -> str:
    entries = person.get(field, [])
    return entries[0].get(key, "") if entries else ""


def contact_fields(person) -> list[tuple[str, str]]:
    """(label, text) of every field that `show` and `update` print; text is "" when there is no value."""
    return [
        ("Name", _display_name(person)),
        ("Emails", ", ".join(_values(person, "emailAddresses"))),
        ("Phones", ", ".join(_values(person, "phoneNumbers"))),
        ("Birthday", _fmt_birthday(person)),
        ("Company", _first(person, "organizations", "name")),
        ("Job title", _first(person, "organizations", "title")),
        ("Note", _first(person, "biographies", "value")),
    ]


def _contact_sources(person) -> list[dict]:
    return [s for s in person.get("metadata", {}).get("sources", []) if s.get("type") == "CONTACT"]


def _get_contact(svc, contact_id: str) -> dict:
    """The saved contact, without data that Google merges in from the person's own profile."""
    m = _ID_RE.fullmatch(contact_id.strip())
    if not m:
        raise ValueError(f"Bad contact id {contact_id!r}: use the people/c... id from `people search --ids`")
    name = f"people/{m.group(1)}"
    not_saved = (f"{name} is not a saved contact of this profile; only saved contacts can be shown and edited "
                 "(see `people search --ids`)")
    try:
        person = svc.people().get(resourceName=name, personFields=CONTACT_FIELDS,
                                  sources=["READ_SOURCE_TYPE_CONTACT"]).execute()
    except HttpError as e:
        if e.resp.status == 404:
            raise ValueError(not_saved) from e
        raise
    if not _contact_sources(person):
        raise ValueError(not_saved)
    return person


def people_show(creds, contact_id: str):
    svc = build("people", "v1", credentials=creds)
    person = _get_contact(svc, contact_id)
    print(f"ID: {person['resourceName']}")
    for label, text in contact_fields(person):
        if text:
            print(f"{label}: {text}")


# ── editing ────────────────────────────────────────────────────────────────
def _edit_list(entries, add, remove, key, label) -> list[dict]:
    for value in remove:
        if not any(key(e.get("value", "")) == key(value) for e in entries):
            raise ValueError(f"The contact has no {label} {value}; nothing was changed")
    dropped = {key(v) for v in remove}
    entries = [e for e in entries if key(e.get("value", "")) not in dropped]
    for value in add:
        if not any(key(e.get("value", "")) == key(value) for e in entries):
            entries.append({"value": value})
    return entries


def _edit_names(entries, edit) -> list[dict]:
    name = entries[0] if entries else {}
    wanted = {k: v for k, v in (("givenName", edit.given_name), ("familyName", edit.family_name))
              if v is not None}
    if all(name.get(k, "") == v for k, v in wanted.items()):
        return entries
    name.update(wanted)
    # Google builds these again from the parts; stale ones would contradict the new name
    for k in ("displayName", "displayNameLastFirst", "unstructuredName"):
        name.pop(k, None)
    return [name]


def _edit_organizations(entries, edit) -> list[dict]:
    org = entries[0] if entries else {}
    for k, v in (("name", edit.company), ("title", edit.job_title)):
        if v:
            org[k] = v
        elif v == "":
            org.pop(k, None)
    empty = not any(v for k, v in org.items() if k not in ("metadata", "type", "formattedType", "current"))
    return ([] if empty else [org]) + entries[1:]


def apply_edit(person: dict, edit: ContactEdit) -> dict:
    """The People API fields that `edit` changes, each with its complete new list (the API replaces a
    field as a whole). Does not modify `person`. Raises ValueError when a value to remove is absent."""
    def current(field):
        return copy.deepcopy(person.get(field, []))

    new = {}
    if edit.given_name is not None or edit.family_name is not None:
        new["names"] = _edit_names(current("names"), edit)
    if edit.add_emails or edit.remove_emails:
        new["emailAddresses"] = _edit_list(current("emailAddresses"), edit.add_emails, edit.remove_emails,
                                           lambda v: v.strip().lower(), "email")
    if edit.add_phones or edit.remove_phones:
        new["phoneNumbers"] = _edit_list(current("phoneNumbers"), edit.add_phones, edit.remove_phones,
                                         _digits, "phone")
    if edit.clear_birthday:
        new["birthdays"] = []
    elif edit.birthday:
        wanted = [{"date": edit.birthday}]
        same = _fmt_birthday(person) == _fmt_birthday({"birthdays": wanted})
        new["birthdays"] = current("birthdays") if same else wanted
    if edit.company is not None or edit.job_title is not None:
        new["organizations"] = _edit_organizations(current("organizations"), edit)
    if edit.note is not None and edit.note != _first(person, "biographies", "value"):
        new["biographies"] = [{"value": edit.note, "contentType": "TEXT_PLAIN"}] if edit.note else []
    return {field: entries for field, entries in new.items() if entries != person.get(field, [])}


def describe_change(before: dict, after: dict) -> list[str]:
    """`<Field>: <old> → <new>` for every field that differs."""
    return [f"{label}: {old or NONE} → {new or NONE}"
            for (label, old), (_, new) in zip(contact_fields(before), contact_fields(after)) if old != new]


def _with_display_name(person: dict) -> dict:
    """Fill in displayName after a name edit, so that a dry run can print the new name."""
    names = person.get("names", [])
    if not names or names[0].get("displayName"):
        return person
    keys = ("honorificPrefix", "givenName", "middleName", "familyName", "honorificSuffix")
    display = " ".join(names[0][k] for k in keys if names[0].get(k))
    return {**person, "names": [{**names[0], "displayName": display}]}


def _is_conflict(e: HttpError) -> bool:
    content = (e.content or b"").decode("utf-8", "replace")
    return e.resp.status == 400 and ("failedPrecondition" in content or "FAILED_PRECONDITION" in content)


def people_update(creds, contact_id: str, edit: ContactEdit, dry_run: bool = False):
    svc = build("people", "v1", credentials=creds)
    person = _get_contact(svc, contact_id)
    resource = person["resourceName"]
    changed = apply_edit(person, edit)
    if not changed:
        print(f"Nothing changed: {_display_name(person) or '(no name)'} ({resource}) already has these values.")
        return

    after = _with_display_name({**person, **changed})
    if not dry_run:
        body = {"resourceName": resource, "metadata": {"sources": _contact_sources(person)}, **changed}
        try:
            svc.people().updateContact(resourceName=resource, updatePersonFields=",".join(changed),
                                       body=body).execute()
        except HttpError as e:
            if _is_conflict(e):
                raise RuntimeError(f"{resource} changed in Google during this command; nothing was written. "
                                   "Run the command again.") from e
            raise
    print(f"{'Dry run, nothing written' if dry_run else 'Updated'}: "
          f"{_display_name(after) or '(no name)'} ({resource})")
    for line in describe_change(person, after):
        print(line)

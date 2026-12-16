import copy
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from googleapiclient.errors import HttpError

from gworkspace import people
from gworkspace.people import ContactEdit, apply_edit, parse_birthday

SOURCE = {"type": "CONTACT", "id": "1", "etag": "#e1"}
ANNA = {
    "resourceName": "people/c1", "etag": "%top",
    "metadata": {"sources": [SOURCE]},
    "names": [{"displayName": "Anna M Petrova", "displayNameLastFirst": "Petrova, Anna M",
               "unstructuredName": "Anna M Petrova", "givenName": "Anna", "middleName": "M",
               "familyName": "Petrova"}],
    "emailAddresses": [{"value": "anna@x.com", "type": "home"}, {"value": "Anna@Work.com", "type": "work"}],
    "phoneNumbers": [{"value": "+7 900 000-00-01", "type": "mobile"}],
    "birthdays": [{"date": {"year": 1990, "month": 3, "day": 14}, "text": "14.03.1990"}],
    "organizations": [{"name": "Acme", "title": "CTO", "type": "work"}, {"name": "Second"}],
    "biographies": [{"value": "met in 2020", "contentType": "TEXT_PLAIN"}],
}


def http_error(status, content=b"{}"):
    return HttpError(SimpleNamespace(status=status, reason="r"), content)


class FakeApi:
    """Records calls; `person` / `results` / `directory` are what Google returns."""

    def __init__(self, person=None, results=(), directory=(), get_error=None, update_error=None,
                 directory_error=None):
        self.person, self.results, self.directory_people = person, results, directory
        self.get_error, self.update_error = get_error, update_error
        self.directory_error = directory_error
        self.gets, self.updates = [], []

    def people(self):
        return self

    def _reply(self, value, error=None):
        def execute():
            if error:
                raise error
            return copy.deepcopy(value)
        return SimpleNamespace(execute=execute)

    def searchContacts(self, **kw):
        return self._reply({"results": [{"person": p} for p in self.results]} if kw["query"] else {})

    def searchDirectoryPeople(self, **kw):
        return self._reply({"people": list(self.directory_people)}, self.directory_error)

    def get(self, **kw):
        self.gets.append(kw)
        return self._reply(self.person, self.get_error)

    def updateContact(self, **kw):
        self.updates.append(kw)
        return self._reply({}, self.update_error)


@pytest.fixture
def use(monkeypatch):
    def install(**kw):
        api = FakeApi(**kw)
        monkeypatch.setattr(people, "build", lambda *a, **k: api)
        return api
    return install


def edit(**options):
    return ContactEdit.from_options(**options)


# ── search ─────────────────────────────────────────────────────────────────
def person(rid, name, emails=(), phones=()):
    return {"resourceName": rid, "names": [{"displayName": name}],
            "emailAddresses": [{"value": e} for e in emails], "phoneNumbers": [{"value": p} for p in phones]}


def test_search_format_and_contacts_without_email(use, capsys):
    use(results=[person("people/c1", "Anna", ["a@x.com"], ["+1"]), person("people/c2", "Bob", (), ["+2", "+3"]),
                 person("people/c3", "Carl")],
        directory=[person("people/9", "Anna Dir", ["a@x.com"]), person("people/8", "Dan", ["d@x.com"])])
    people.people_search(None, "q")
    assert capsys.readouterr().out.splitlines() == [
        "Anna — a@x.com  [contact]", "Bob — +2  [contact]", "Carl  [contact]", "Dan — d@x.com  [directory]"]


def test_search_ids_only_for_saved_contacts(use, capsys):
    use(results=[person("people/c1", "Anna", ["a@x.com"]), person("people/c2", "Anna copy", ["a@x.com"])],
        directory=[person("people/8", "Dan", ["d@x.com"])])
    people.people_search(None, "q", show_ids=True)
    assert capsys.readouterr().out.splitlines() == [
        "Anna — a@x.com  [contact]  people/c1", "Anna copy — a@x.com  [contact]  people/c2",
        "Dan — d@x.com  [directory]"]


def test_search_nothing(use, capsys):
    use()
    people.people_search(None, "q")
    assert capsys.readouterr().out == "No people found for 'q'.\n"


def test_search_on_an_account_without_a_directory(use, capsys):
    results = [person("people/c1", "Anna", ["a@x.com"])]
    use(results=results, directory_error=http_error(400, b'{"error": {"message": "Must be a G Suite domain user."}}'))
    people.people_search(None, "q")
    assert capsys.readouterr().out == "Anna — a@x.com  [contact]\n"
    use(results=results, directory_error=http_error(403))
    with pytest.raises(HttpError):
        people.people_search(None, "q")


# ── show ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("contact_id", ["people/c1", "c1"])
def test_show(use, capsys, contact_id):
    api = use(person=ANNA)
    people.people_show(None, contact_id)
    assert capsys.readouterr().out.splitlines() == [
        "ID: people/c1", "Name: Anna M Petrova", "Emails: anna@x.com, Anna@Work.com",
        "Phones: +7 900 000-00-01", "Birthday: 1990-03-14", "Company: Acme", "Job title: CTO",
        "Note: met in 2020"]
    assert api.gets[0]["resourceName"] == "people/c1"
    assert api.gets[0]["sources"] == ["READ_SOURCE_TYPE_CONTACT"]


@pytest.mark.parametrize("birthday, text", [
    ({"date": {"month": 3, "day": 14}}, "03-14"),
    ({"date": {"year": 0, "month": 3, "day": 14}}, "03-14"),
    ({"text": "mid March"}, "mid March"),
])
def test_show_birthday_forms_and_omits_empty_fields(use, capsys, birthday, text):
    use(person={"resourceName": "people/c1", "metadata": {"sources": [SOURCE]}, "birthdays": [birthday]})
    people.people_show(None, "c1")
    assert capsys.readouterr().out.splitlines() == ["ID: people/c1", f"Birthday: {text}"]


# ── birthday ───────────────────────────────────────────────────────────────
def test_parse_birthday():
    assert parse_birthday("1990-03-14") == {"year": 1990, "month": 3, "day": 14}
    assert parse_birthday("03-14") == {"month": 3, "day": 14}
    assert parse_birthday("02-29") == {"month": 2, "day": 29}
    assert parse_birthday("1992-02-29") == {"year": 1992, "month": 2, "day": 29}


@pytest.mark.parametrize("value", [
    "1990-02-30", "1990-02-29", "02-30", "13-01", "0000-01-01", "03/04/1990", "3-14", "14.03.1990", "",
    (date.today() + timedelta(days=2)).isoformat()])
def test_parse_birthday_rejects(value):
    with pytest.raises(ValueError) as exc:
        parse_birthday(value)
    assert repr(value) in str(exc.value)


# ── apply_edit ─────────────────────────────────────────────────────────────
def test_birthday_set_replace_clear():
    assert apply_edit({}, edit(birthday="03-14")) == {"birthdays": [{"date": {"month": 3, "day": 14}}]}
    assert apply_edit(ANNA, edit(birthday="1990-03-15")) == {
        "birthdays": [{"date": {"year": 1990, "month": 3, "day": 15}}]}
    assert apply_edit(ANNA, edit(clear_birthday=True)) == {"birthdays": []}


def test_same_values_are_no_change():
    assert apply_edit(ANNA, edit(birthday="1990-03-14", given_name="Anna", company="Acme", note="met in 2020",
                                 add_emails=["ANNA@x.com"], add_phones=["+79000000001"])) == {}
    assert apply_edit({}, edit(clear_birthday=True, note="", company="")) == {}


def test_name_keeps_middle_name_and_drops_stale_display_name():
    assert apply_edit(ANNA, edit(family_name="Ivanova")) == {
        "names": [{"givenName": "Anna", "middleName": "M", "familyName": "Ivanova"}]}


def test_organization_edits_first_only():
    assert apply_edit(ANNA, edit(job_title="CEO"))["organizations"] == [
        {"name": "Acme", "title": "CEO", "type": "work"}, {"name": "Second"}]
    assert apply_edit(ANNA, edit(company="", job_title=""))["organizations"] == [{"name": "Second"}]
    assert apply_edit({}, edit(company="New"))["organizations"] == [{"name": "New"}]


def test_emails_and_phones():
    assert apply_edit(ANNA, edit(add_emails=["new@x.com"], remove_emails=["anna@work.com"])) == {
        "emailAddresses": [{"value": "anna@x.com", "type": "home"}, {"value": "new@x.com"}]}
    assert apply_edit(ANNA, edit(add_phones=["+7 900 000-00-02"])) == {
        "phoneNumbers": [{"value": "+7 900 000-00-01", "type": "mobile"}, {"value": "+7 900 000-00-02"}]}
    assert apply_edit(ANNA, edit(remove_phones=["79000000001"])) == {"phoneNumbers": []}


def test_absent_remove_is_an_error():
    with pytest.raises(ValueError, match="x@y.com"):
        apply_edit(ANNA, edit(remove_emails=["x@y.com"], birthday="03-14"))


def test_note_and_input_not_modified():
    before = copy.deepcopy(ANNA)
    assert apply_edit(ANNA, edit(note="")) == {"biographies": []}
    assert apply_edit(ANNA, edit(note="new"))["biographies"][0]["value"] == "new"
    apply_edit(ANNA, edit(given_name="X", company="Y", add_phones=["5"]))
    assert ANNA == before


# ── people_update ──────────────────────────────────────────────────────────
def test_update_sends_only_changed_fields_with_source_etag(use, capsys):
    api = use(person=ANNA)
    people.people_update(None, "c1", edit(birthday="03-14", note="met in 2020"))
    assert api.updates == [{
        "resourceName": "people/c1", "updatePersonFields": "birthdays",
        "body": {"resourceName": "people/c1", "metadata": {"sources": [SOURCE]},
                 "birthdays": [{"date": {"month": 3, "day": 14}}]}}]
    assert capsys.readouterr().out.splitlines() == [
        "Updated: Anna M Petrova (people/c1)", "Birthday: 1990-03-14 → 03-14"]


def test_update_clear_birthday_report(use, capsys):
    api = use(person=ANNA)
    people.people_update(None, "c1", edit(clear_birthday=True))
    assert api.updates[0]["body"]["birthdays"] == []
    assert "Birthday: 1990-03-14 → (none)" in capsys.readouterr().out


def test_dry_run_and_no_change_do_not_write(use, capsys):
    api = use(person=ANNA)
    people.people_update(None, "c1", edit(family_name="Ivanova"), dry_run=True)
    assert capsys.readouterr().out.splitlines() == [
        "Dry run, nothing written: Anna M Ivanova (people/c1)", "Name: Anna M Petrova → Anna M Ivanova"]
    people.people_update(None, "c1", edit(birthday="1990-03-14"))
    assert capsys.readouterr().out.startswith("Nothing changed")
    with pytest.raises(ValueError):
        people.people_update(None, "c1", edit(remove_phones=["5"], birthday="03-14"))
    assert api.updates == []


@pytest.mark.parametrize("kw", [
    {"person": {"resourceName": "people/9", "metadata": {"sources": [{"type": "DOMAIN_PROFILE"}]}}},
    {"get_error": http_error(404)},
])
def test_update_refuses_people_without_a_saved_contact(use, kw):
    api = use(**kw)
    with pytest.raises(ValueError, match="only saved contacts"):
        people.people_update(None, "people/9", edit(birthday="03-14"))
    assert api.updates == []


def test_conflict_is_explained_and_other_errors_pass(use):
    use(person=ANNA, update_error=http_error(400, b'{"error": {"status": "FAILED_PRECONDITION"}}'))
    with pytest.raises(RuntimeError, match="Run the command again"):
        people.people_update(None, "c1", edit(birthday="03-14"))
    use(person=ANNA, update_error=http_error(400, b'{"error": {"status": "INVALID_ARGUMENT"}}'))
    with pytest.raises(HttpError):
        people.people_update(None, "c1", edit(birthday="03-14"))

import pytest

from agent_dispatcher.notes import NoteError, Status, parse_note, write_status

NOTE = """\
# Sprint

Some text, and a list that is not for the agents:

- [ ] buy coffee
- [ ] read [[spec|the spec]]
- [ ] api | Build the API | python | p1 | 4000 | after: spec, db
    Use FastAPI.

    - [ ] this is part of the details | not | a | task | here
- [x] spec | Read the spec | writing | p2 | 500
- [!] db | Create the tables | sql | p0 | 1000
"""


def test_reads_every_field_in_the_order_of_the_note():
    api, spec, db = parse_note(NOTE)
    assert (api.id, api.title, api.skill) == ("api", "Build the API", "python")
    assert (api.priority, api.tokens, api.after) == (1, 4000, ("spec", "db"))
    assert (api.status, spec.status, db.status) == (Status.READY, Status.DONE, Status.BLOCKED)


def test_details_are_the_indented_lines():
    api, spec, _ = parse_note(NOTE)
    assert api.details.startswith("Use FastAPI.\n\n- [ ] this is part of the details")
    assert spec.details == ""


def test_reads_a_task_in_progress_and_other_marks():
    marks = {"/": Status.RUNNING, "X": Status.DONE, "?": Status.READY}
    for mark, status in marks.items():
        [task] = parse_note(f"- [{mark}] a | A | python | p1 | 10")
        assert task.status == status


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("- [ ] a | A | python | p1", "line 1: expected"),
        ("- [ ] a | A | python | p1 | 10 | after: b | extra", "line 1: expected"),
        ("- [ ] two words | A | python | p1 | 10", "not a valid id"),
        ("- [ ] ../a | A | python | p1 | 10", "not a valid id"),
        ("- [ ] a | A | python | high | 10", "priority"),
        ("- [ ] a | A | python | p1 | many", "tokens"),
        ("- [ ] a | A | python | p1 | -5", "tokens"),
        ("- [ ] a | A | python | p1 | 10 | b", "expected 'after"),
        ("- [ ] a | A | python | p1 | 10 | after:", "'nothing'"),
        ("- [ ] a | A | python | p1 | 10 | after: b", "'b', which does not exist"),
        ("- [ ] a | A | python | p1 | 10 | after: a", "a -> a"),
    ],
)
def test_mistakes_are_explained(line, message):
    with pytest.raises(NoteError, match=message):
        parse_note(line)


def test_repeated_id_and_cycle_are_mistakes():
    with pytest.raises(NoteError, match="line 2: the id a is repeated"):
        parse_note("- [ ] a | A | python | p1 | 10\n" * 2)
    with pytest.raises(NoteError, match="wait for each other"):
        parse_note(
            "- [ ] a | A | python | p1 | 10 | after: b\n- [ ] b | B | python | p1 | 10 | after: a"
        )


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_writing_a_status_changes_one_character(tmp_path, newline):
    path = tmp_path / "tasks.md"
    before = (NOTE + "ñandú sin salto final").replace("\n", newline)
    path.write_bytes(before.encode())
    path.chmod(0o600)
    mode = path.stat().st_mode
    assert write_status(path, "api", Status.DONE)
    after = path.read_bytes().decode()
    assert after == before.replace("[ ] api", "[x] api")
    assert path.stat().st_mode == mode
    assert [file.name for file in tmp_path.iterdir()] == ["tasks.md"]


def test_writing_the_status_of_a_deleted_task_changes_nothing(tmp_path):
    path = tmp_path / "tasks.md"
    path.write_text(NOTE, "utf-8")
    assert not write_status(path, "gone", Status.DONE)
    assert path.read_text("utf-8") == NOTE

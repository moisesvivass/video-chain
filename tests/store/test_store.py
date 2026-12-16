import sqlite3
from pathlib import Path

import pytest

from tests.factories import NOW, media
from videochain.domain.models import Sound, Visibility
from videochain.domain.states import Event, IllegalTransition, State
from videochain.store.db import MIGRATIONS, Database
from videochain.store.events import EventLog
from videochain.store.posts import PostRepo
from videochain.store.targets import NotEditable, Outcome, TargetRepo


@pytest.fixture
def db(tmp_path: Path) -> Database:
    return Database(tmp_path / "chain.db")


@pytest.fixture
def targets(db: Database) -> TargetRepo:
    return TargetRepo(db)


@pytest.fixture
def target_id(db: Database, targets: TargetRepo) -> int:
    post = PostRepo(db).add(Path("video.mp4"), "f" * 64, media(), "", NOW)
    return targets.create(post.id, "local", "acct", Visibility.PRIVATE, Sound.KEEP, NOW).id


def approved(targets: TargetRepo, target_id: int, digest: str = "d1") -> None:
    targets.write_draft(target_id, text="hi", title="t", tags=(), author="person", now=NOW)
    targets.approve(target_id, digest, NOW)


def test_migrates_once_and_reopens(tmp_path: Path) -> None:
    Database(tmp_path / "a.db").close()
    assert Database(tmp_path / "a.db").version == len(MIGRATIONS)


def test_a_database_from_before_advice_keeps_its_errors(tmp_path: Path) -> None:
    """A chain.db made by the first schema opens with its rows as they were and no advice on them."""
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(MIGRATIONS[0])
    old.execute(
        "INSERT INTO posts VALUES (1, 'v.mp4', ?, 1, 1080, 1920, 1, 1, 30, '', '2026-01-01T00:00:00+00:00')",
        ("f" * 64,),
    )
    old.execute(
        "INSERT INTO targets (id, post_id, platform, account_id, state, visibility, sound, options_json, "
        "updated_at, last_error) VALUES (1, 1, 'local', 'a', 'failed', 'private', 'keep', '{}', "
        "'2026-01-01T00:00:00+00:00', 'HTTP 400: nope')"
    )
    old.execute("PRAGMA user_version = 1")
    old.commit()
    old.close()
    record = TargetRepo(Database(path)).get(1)
    assert (record.last_error, record.last_advice) == ("HTTP 400: nope", None)


def test_the_advice_is_written_with_its_error_and_cleared_with_it(targets: TargetRepo, target_id: int) -> None:
    approved(targets, target_id)
    targets.apply(target_id, Event.START, NOW, digest="d1")
    paused = targets.apply(target_id, Event.PAUSE, NOW, outcome=Outcome(error="HTTP 401", advice="Connect it again."))
    assert (paused.last_error, paused.last_advice) == ("HTTP 401", "Connect it again.")
    assert targets.apply(target_id, Event.RESUME, NOW).last_advice is None


def test_events_are_append_only(db: Database, target_id: int) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.conn.execute("UPDATE events SET kind = 'x'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.conn.execute("DELETE FROM events")


def test_the_database_itself_refuses_a_second_open_intent(db: Database, target_id: int) -> None:
    db.conn.execute("INSERT INTO intents (target_id, digest, opened_at) VALUES (?, 'd', 'now')", (target_id,))
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute("INSERT INTO intents (target_id, digest, opened_at) VALUES (?, 'd', 'now')", (target_id,))


def test_full_path_records_state_intent_and_events(db: Database, targets: TargetRepo, target_id: int) -> None:
    approved(targets, target_id)
    assert targets.approved_digest(target_id) == "d1"

    targets.apply(target_id, Event.START, NOW, digest="d1")
    targets.save_checkpoint(target_id, {"session": "https://upload/1"}, NOW)
    intent = targets.open_intent(target_id)
    assert intent is not None
    assert intent.checkpoint == {"session": "https://upload/1"}

    record = targets.apply(target_id, Event.PUBLISHED, NOW, outcome=Outcome(remote_id="r1", remote_url="https://p/1"))
    assert (record.state, record.remote_id, record.remote_url) == (State.PUBLISHED, "r1", "https://p/1")
    assert targets.open_intent(target_id) is not None, "a published upload keeps its intent: never again"

    kinds = [e.kind for e in EventLog(db).for_target(target_id)]
    assert kinds == ["created", "draft", "approve", "start", "checkpoint", "published"]


def test_an_edit_voids_the_approval(targets: TargetRepo, target_id: int) -> None:
    approved(targets, target_id)
    draft = targets.write_draft(target_id, text="changed", title="t", tags=(), author="person", now=NOW)
    assert draft.version == 2
    assert targets.get(target_id).state is State.DRAFTED
    assert targets.approved_digest(target_id) is None


def test_settings_change_voids_the_approval(targets: TargetRepo, target_id: int) -> None:
    approved(targets, target_id)
    record = targets.change_settings(target_id, NOW, visibility=Visibility.PUBLIC)
    assert (record.state, record.visibility) == (State.DRAFTED, Visibility.PUBLIC)
    assert targets.approved_digest(target_id) is None


def test_failure_releases_the_intent_so_a_new_approval_can_start(targets: TargetRepo, target_id: int) -> None:
    approved(targets, target_id)
    targets.apply(target_id, Event.START, NOW, digest="d1")
    record = targets.apply(target_id, Event.FAIL, NOW, outcome=Outcome(error="rejected: too long"))
    assert (record.state, record.last_error) == (State.FAILED, "rejected: too long")
    assert targets.open_intent(target_id) is None
    targets.write_draft(target_id, text="shorter", title="t", tags=(), author="person", now=NOW)
    targets.approve(target_id, "d2", NOW)
    targets.apply(target_id, Event.START, NOW, digest="d2")


def test_uncertain_keeps_the_intent_until_a_person_decides(targets: TargetRepo, target_id: int) -> None:
    approved(targets, target_id)
    targets.apply(target_id, Event.START, NOW, digest="d1")
    targets.apply(target_id, Event.UNCERTAIN, NOW, outcome=Outcome(error="timeout"))
    assert targets.open_intent(target_id) is not None
    targets.apply(target_id, Event.NOT_POSTED, NOW, outcome=Outcome(release_reason="person: not posted"))
    assert targets.open_intent(target_id) is None


def test_an_illegal_transition_writes_nothing(db: Database, targets: TargetRepo, target_id: int) -> None:
    targets.write_draft(target_id, text="hi", title="t", tags=(), author="person", now=NOW)
    with pytest.raises(IllegalTransition):
        targets.apply(target_id, Event.START, NOW, digest="d1")
    assert targets.open_intent(target_id) is None
    assert targets.get(target_id).state is State.DRAFTED


def test_pause_records_until_and_resume_clears_it(targets: TargetRepo, target_id: int) -> None:
    approved(targets, target_id)
    targets.apply(target_id, Event.START, NOW, digest="d1")
    assert targets.apply(target_id, Event.PAUSE, NOW, outcome=Outcome(paused_until=NOW)).paused_until == NOW
    assert targets.apply(target_id, Event.RESUME, NOW).paused_until is None


def test_prepared_file_change_after_approval_voids_it(targets: TargetRepo, target_id: int) -> None:
    targets.set_prepared(target_id, Path("a.mp4"), "1" * 64, NOW)
    approved(targets, target_id)
    targets.set_prepared(target_id, Path("a.mp4"), "1" * 64, NOW)  # same file: nothing changes
    assert targets.get(target_id).state is State.APPROVED
    targets.set_prepared(target_id, Path("b.mp4"), "2" * 64, NOW)
    assert targets.get(target_id).state is State.DRAFTED


def test_nothing_changes_once_uploading(targets: TargetRepo, target_id: int) -> None:
    approved(targets, target_id)
    targets.apply(target_id, Event.START, NOW, digest="d1")
    with pytest.raises(NotEditable):
        targets.write_draft(target_id, text="x", title="t", tags=(), author="person", now=NOW)
    with pytest.raises(NotEditable):
        targets.set_prepared(target_id, Path("c.mp4"), "3" * 64, NOW)


def test_checkpoint_needs_an_open_intent(targets: TargetRepo, target_id: int) -> None:
    with pytest.raises(LookupError):
        targets.save_checkpoint(target_id, {"x": 1}, NOW)


def test_in_states(targets: TargetRepo, target_id: int) -> None:
    approved(targets, target_id)
    assert [t.id for t in targets.in_states(State.APPROVED, State.QUEUED)] == [target_id]
    assert targets.in_states(State.PUBLISHED) == []


def test_a_statement_is_never_built_from_an_unknown_column(db: Database, target_id: int) -> None:
    with pytest.raises(ValueError, match="not a writable target column"):
        TargetRepo._set(db.conn, target_id, {"state = 'verified' --": "x"})


def test_the_column_allow_list_names_only_real_columns(db: Database) -> None:
    from videochain.store.targets import _COLUMNS

    real = {row["name"] for row in db.conn.execute("PRAGMA table_info(targets)")}
    assert real >= _COLUMNS


def test_a_first_version_database_gains_phones_and_keeps_its_approvals(tmp_path: Path) -> None:
    import sqlite3

    from videochain.store.db import _statements

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    for statement in _statements(MIGRATIONS[0]):
        conn.execute(statement)
    conn.execute("PRAGMA user_version = 1")
    conn.execute("INSERT INTO posts VALUES (1, 'a.mp4', 'h', 1, 1, 1, 1, 1, 1, '', '2026-12-01T00:00:00+00:00')")
    conn.execute(
        "INSERT INTO targets (id, post_id, platform, account_id, state, visibility, sound, updated_at)"
        " VALUES (1, 1, 'local', 'me', 'approved', 'private', 'keep', '2026-12-01T00:00:00+00:00')"
    )
    conn.execute("INSERT INTO approvals (target_id, digest, approved_at) VALUES (1, 'd', '2026-12-01T00:00:00+00:00')")
    conn.commit()
    conn.close()
    db = Database(path)
    assert db.version == len(MIGRATIONS)
    assert [tuple(r) for r in db.conn.execute("SELECT digest, via FROM approvals")] == [("d", "")]
    assert db.conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0] == 0


def test_two_connections_opening_a_new_file_at_once_both_get_the_whole_schema(tmp_path: Path) -> None:
    """The scheduled sender and the first tool call open a new chain.db together (seen on macOS CI): neither
    finds it locked and no migration runs twice."""
    import threading

    path = tmp_path / "new.db"
    start = threading.Barrier(4)
    errors: list[BaseException] = []

    def open_it() -> None:
        try:
            start.wait()
            Database(path).close()
        except BaseException as err:
            errors.append(err)

    threads = [threading.Thread(target=open_it) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors and Database(path).version == len(MIGRATIONS)

import sys

import pytest
from conftest import commit, git

from agent_dispatcher.workspace import GitError, Workspace, is_repository


@pytest.fixture
def workspace(repository, tmp_path):
    workspace = Workspace(repository, "agents", tmp_path / "work")
    workspace.prepare()
    return workspace


def files(repository, branch="agents"):
    return git(repository, "ls-tree", "-r", "--name-only", branch).split()


def finish(workspace, copy, name, check=lambda: None):
    """Write a file, save it and add it to the branch."""
    (copy.folder / name).write_text(name, "utf-8")
    assert workspace.commit(copy, f"Write {name}", "ada")
    return workspace.merge(copy, "ada", check, lambda commit: None)


def test_work_reaches_the_branch_and_nothing_else_changes(workspace, repository):
    before = git(repository, "rev-parse", "main")
    (repository / "draft.txt").write_text("not saved", "utf-8")
    copy = workspace.open("1")
    assert not (copy.folder / "draft.txt").exists()
    assert finish(workspace, copy, "new.txt") is None
    workspace.close(copy)

    assert files(repository) == ["README.md", "new.txt"]
    assert git(repository, "rev-parse", "main") == before
    assert git(repository, "status", "--short") == "?? draft.txt"
    assert git(repository, "log", "-1", "--format=%an", "agents") == "ada (agent-dispatcher)"
    assert not copy.folder.exists()


def test_next_copy_starts_with_the_finished_work(workspace):
    finish(workspace, workspace.open("1"), "one.txt")
    assert (workspace.open("2").folder / "one.txt").exists()


def test_work_finished_meanwhile_is_joined_and_checked_again(workspace, repository):
    first, second = workspace.open("1"), workspace.open("2")
    assert finish(workspace, first, "one.txt") is None
    seen = []

    def check():
        seen.append(sorted(path.name for path in second.folder.glob("*.txt")))

    assert finish(workspace, second, "two.txt", check) is None
    assert seen == [["one.txt", "two.txt"]]
    assert files(repository) == ["README.md", "one.txt", "two.txt"]


def test_two_changes_that_are_wrong_together_are_not_joined(workspace, repository):
    first, second = workspace.open("1"), workspace.open("2")
    finish(workspace, first, "one.txt")
    problem = finish(workspace, second, "two.txt", lambda: "the check failed")
    assert problem == "with work that was finished meanwhile, the check failed"
    assert files(repository) == ["README.md", "one.txt"]


def test_conflict_is_a_problem_of_the_attempt(workspace, repository):
    first, second = workspace.open("1"), workspace.open("2")
    finish(workspace, first, "same.txt")
    (second.folder / "same.txt").write_text("another text", "utf-8")
    workspace.commit(second, "Write", "bob")
    assert "conflicts" in workspace.merge(second, "bob", lambda: None, lambda commit: None)
    assert git(repository, "show", "agents:same.txt") == "same.txt"


def test_an_attempt_without_changes_is_noticed(workspace):
    copy = workspace.open("1")
    assert not workspace.commit(copy, "Nothing", "ada")
    git(copy.folder, "commit", "--allow-empty", "--message", "Looks like work")
    assert not workspace.commit(copy, "Nothing", "ada")


def test_commits_of_the_agent_count_as_changes(workspace, repository):
    copy = workspace.open("1")
    commit(copy.folder, own__txt="made by the agent")
    assert workspace.commit(copy, "Unused", "ada")
    assert workspace.merge(copy, "ada", lambda: None, lambda commit: None) is None
    assert "own.txt" in files(repository)


def test_changed_files_among_the_protected_ones(workspace, repository):
    copy = workspace.open("1")
    (copy.folder / "README.md").write_text("changed", "utf-8")
    (copy.folder / "code.py").write_text("", "utf-8")
    workspace.commit(copy, "Change", "ada")
    assert workspace.changed(copy, ["README.md", "tests"]) == "README.md"
    assert workspace.changed(copy, ["tests"]) == ""
    assert workspace.changed(copy, []) == ""


def test_hooks_that_an_agent_could_change_are_not_run(workspace, repository):
    git(repository, "config", "core.hooksPath", "hooks")
    copy = workspace.open("1")
    hook = copy.folder / "hooks" / "pre-commit"
    hook.parent.mkdir()
    hook.write_text(f"#!{sys.executable}\nraise SystemExit(1)\n", "utf-8")
    hook.chmod(0o755)
    assert workspace.commit(copy, "Try", "ada")


def test_copies_left_by_a_crash_are_deleted(workspace, repository, tmp_path):
    copy = workspace.open("1")
    (copy.folder / "half.txt").write_text("", "utf-8")
    Workspace(repository, "agents", tmp_path / "work").prepare()
    assert not copy.folder.exists()
    assert git(repository, "worktree", "list").count("\n") == 0


def test_branch_that_a_person_has_open_is_refused(workspace, repository):
    git(repository, "switch", "--quiet", "agents")
    with pytest.raises(GitError, match="agents is open"):
        workspace.prepare()


def test_knows_if_a_commit_was_added(workspace, repository):
    copy = workspace.open("1")
    (copy.folder / "new.txt").write_text("", "utf-8")
    workspace.commit(copy, "Write", "ada")
    mine = git(copy.folder, "rev-parse", "HEAD")
    assert not workspace.has(mine)
    workspace.merge(copy, "ada", lambda: None, lambda commit: None)
    assert workspace.has(mine)
    assert not workspace.has("0" * 40)


def test_recognizes_a_repository(repository, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert is_repository(repository)
    assert not is_repository(empty)
    git(empty, "init", "--quiet")
    assert not is_repository(empty)
    (repository / "inside").mkdir()
    assert not is_repository(repository / "inside")

"""Gives each attempt its own copy of a Git repository, and joins the good ones.

Your files and your branches are never touched. Finished work goes to a separate
branch, and you decide what to do with it. See docs/decisions.md.
"""

import os
import shutil
import stat
import subprocess
import threading
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path


class GitError(Exception):
    """Git could not do something. The message is its own."""


@dataclass(frozen=True, slots=True)
class Copy:
    folder: Path
    base: str


class Workspace:
    def __init__(self, repository: Path, branch: str, copies: Path) -> None:
        self.repository = repository
        self.branch = branch
        self.copies = copies
        self._reference = f"refs/heads/{branch}"
        self._merging = threading.Lock()
        self._copying = threading.Lock()

    def prepare(self) -> None:
        """Create the branch the first time, and delete the copies left by a crash."""
        for folder in self.copies.glob("*"):
            self._remove(folder)
        self._git(self.repository, "worktree", "prune")
        if f"branch {self._reference}\n" in self._git(
            self.repository, "worktree", "list", "--porcelain", strip=False
        ):
            raise GitError(f"the branch {self.branch} is open in {self.repository}: use another")
        if not self._git(self.repository, "branch", "--list", self.branch):
            self._git(self.repository, "branch", self.branch, "HEAD")

    def open(self, name: str) -> Copy:
        """Make a copy with all the finished work so far."""
        folder = self.copies / name
        with self._copying:
            self._git(self.repository, "worktree", "add", "--detach", str(folder), self._reference)
        return Copy(folder, self._git(folder, "rev-parse", "HEAD"))

    def close(self, copy: Copy) -> None:
        with self._copying:
            self._remove(copy.folder)

    def commit(self, copy: Copy, message: str, agent: str) -> bool:
        """Save what the agent did. False if it changed nothing."""
        self._git(copy.folder, "add", "--all")
        if self._git(copy.folder, "status", "--porcelain"):
            self._git(copy.folder, *_identity(agent), "commit", "--quiet", "--message", message)
        # The agent can also make commits on its own, so compare the files.
        before, after = f"{copy.base}^{{tree}}", "HEAD^{tree}"
        return self._git(copy.folder, "rev-parse", before) != self._git(
            copy.folder, "rev-parse", after
        )

    def changed(self, copy: Copy, paths: Sequence[str]) -> str:
        """The names of the changed files among these paths."""
        if not paths:
            return ""
        names = self._git(copy.folder, "diff", "--name-only", copy.base, "HEAD", "--", *paths)
        return ", ".join(names.splitlines())

    def difference(self, copy: Copy) -> str:
        """The change of the agent, as Git shows it."""
        return self._git(copy.folder, "diff", "--no-color", "--no-ext-diff", copy.base, "HEAD")

    def merge(
        self,
        copy: Copy,
        agent: str,
        check: Callable[[], str | None],
        about_to_merge: Callable[[str], None],
    ) -> str | None:
        """Add the copy to the branch. Return what went wrong, if anything.

        If other work arrived meanwhile, join both and check again: two changes that
        are right on their own can be wrong together.
        """
        with self._merging:
            folder = copy.folder
            tip = self._git(folder, "rev-parse", self._reference)
            if not self._contains(folder, tip, "HEAD"):
                try:
                    self._git(folder, *_identity(agent), "merge", "--no-edit", "--quiet", tip)
                except GitError:
                    return "it conflicts with work that was finished meanwhile"
                if problem := check():
                    return f"with work that was finished meanwhile, {problem}"
            commit = self._git(folder, "rev-parse", "HEAD")
            about_to_merge(commit)
            # Git refuses if the branch is no longer where it was.
            self._git(self.repository, "update-ref", self._reference, commit, tip)
        return None

    def has(self, commit: str) -> bool:
        """Whether the branch already contains the commit."""
        try:
            return self._contains(self.repository, commit, self._reference)
        except GitError:
            return False

    def _remove(self, folder: Path) -> None:
        try:
            self._git(self.repository, "worktree", "remove", "--force", "--force", str(folder))
        except GitError:
            # On Windows, a file can still be in use. The next run tries again.
            with suppress(OSError):
                delete(folder)
            self._git(self.repository, "worktree", "prune")

    def _contains(self, folder: Path, old: str, new: str) -> bool:
        return self._git(folder, "merge-base", old, new) == self._git(folder, "rev-parse", old)

    def _git(self, folder: Path, *arguments: str, strip: bool = True) -> str:
        # Hooks can live in files that an agent changed, so they are never run.
        command = ["git", "-c", f"core.hooksPath={os.devnull}", *arguments]
        result = subprocess.run(
            command, cwd=folder, capture_output=True, encoding="utf-8", errors="replace"
        )
        if result.returncode:
            raise GitError(result.stderr.strip() or f"git {arguments[0]} failed")
        return result.stdout.strip() if strip else result.stdout


def is_repository(folder: Path) -> bool:
    """Whether the folder is the top of a Git repository with at least one commit."""
    command = ["git", "rev-parse", "--verify", "--quiet", "HEAD", "--show-prefix"]
    result = subprocess.run(command, cwd=folder, capture_output=True, encoding="utf-8")
    return result.returncode == 0 and len(result.stdout.split()) == 1


def _identity(agent: str) -> tuple[str, ...]:
    """Sign as the agent, so nobody takes its work for a person's."""
    return (
        *("-c", f"user.name={agent} (agent-dispatcher)"),
        *("-c", f"user.email={agent}@agent-dispatcher.invalid"),
        *("-c", "commit.gpgSign=false"),
    )


def delete(folder: Path) -> None:
    """Windows does not delete read-only files, and Git makes some."""

    def try_again(function: Callable[[str], None], path: str, _error: Exception) -> None:
        os.chmod(path, stat.S_IWRITE)
        function(path)

    shutil.rmtree(folder, onexc=try_again)

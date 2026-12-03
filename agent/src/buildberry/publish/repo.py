"""The project's repo, through a clone that only this program uses.

The clone has no files to work in. A commit is put together from the newest one and the decisions' files, so nothing
else can change. It's pushed as a normal push, which the other side refuses if somebody was faster. Then the newest
commit is taken in and the files go on top of that. Nothing is ever forced.

The clone holds only what's needed to add a commit, and it's made anew when the program starts or something went wrong.
"""

import asyncio
import logging
import os
import re
import shutil
import signal
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path, PurePosixPath

from pydantic import Field, field_validator

from ..contracts.decision import DECISIONS_FOLDER
from ..settings import Settings

log = logging.getLogger(__name__)

GIT_SECONDS = 60.0
"""A git command that takes longer is stopped. A connection can hang for very long."""

NEWEST = "refs/project/newest"

_ADDRESS = re.compile(
    r"https://[^\s@?#]+|ssh://([\w.-]+@)?[^\s@:?#/]+(:\d+)?/[^\s?#]+|[\w.-]+@[\w.-]+:[^\s:]+|file:///\S+|/\S+"
)
_NOT_HANDED_ON = re.compile(
    r"GIT_(TRACE.*|CURL_VERBOSE|DIR|WORK_TREE|INDEX_FILE|OBJECT_DIRECTORY|ALTERNATE_.*|COMMON_DIR|NAMESPACE|PREFIX)"
)
"""Variables that point git at another repo, or make it print what it sends to log in."""


class ProjectSettings(Settings):
    repo: str
    branch: str = Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")

    @field_validator("repo")
    @classmethod
    def _has_no_password(cls, repo: str) -> str:
        """The address itself is never in the message, because it may have a password in it."""
        if repo and not _ADDRESS.fullmatch(repo):
            raise ValueError(
                "this takes an address such as https://github.com/owner/name.git or git@github.com:owner/name.git, "
                "with no password or token in it, because the server's own git login is used"
            )
        return repo


class RepoProblem(Exception):
    """The repo can't be read or written now. The message can be shown to a person."""


class _GitFailed(Exception):
    pass


class Repo:
    def __init__(self, settings: ProjectSettings, folder: Path) -> None:
        self._address = settings.repo
        self._branch = settings.branch
        self._folder = folder
        self._newest: str | None = None
        self._blobs: dict[str, str] = {}

    @property
    def decisions(self) -> frozenset[str] | None:
        """The IDs of the decisions that have a file there. None until the repo was read."""
        return frozenset(self._blobs) if self._newest else None

    async def open(self) -> None:
        """Make the clone, and find out whether the login may push."""
        shutil.rmtree(self._folder, ignore_errors=True)
        self._folder.mkdir(parents=True)
        await self._git("init", "--quiet", "--bare", "--template=")
        await self._read()
        try:
            await self._push(self._newest or "", "--dry-run")
        except _GitFailed:
            raise self._refused() from None

    async def save(self, files: Mapping[str, str]) -> bool:
        """Add one commit with these files, by the ID of the decision, and push it. Nothing is added if all are there.

        False if somebody else pushed meanwhile. Their commit has been taken in, so it can be tried again.
        """
        blobs = {}
        for name, text in files.items():
            blob = await self._git("hash-object", "-w", "--stdin", given=text)
            if self._blobs.get(name) != blob:
                blobs[name] = blob
        if not blobs:
            return True
        before = self._newest
        assert before is not None
        commit = await self._commit(before, blobs)
        try:
            await self._push(commit)
        except _GitFailed:
            await self._read()
            if self._newest == before:
                raise self._refused() from None
            return False
        self._newest = commit
        self._blobs |= blobs
        return True

    async def _read(self) -> None:
        """Take in the newest commit."""
        branch = f"refs/heads/{self._branch}"
        try:
            await self._git("fetch", "--quiet", "--no-tags", "--depth=1", "--", self._address, f"+{branch}:{NEWEST}")
        except _GitFailed as problem:
            if "couldn't find remote ref" in str(problem):
                note = f"{self._address} has no branch `{self._branch}`. Make it, or name another one as `branch`"
                raise RepoProblem(f"{note} in agent/settings/project.toml.") from None
            note = f"{self._address} can't be reached. Check this server's internet, and that"
            raise RepoProblem(f"{note} `git ls-remote {self._address}` works on it.") from None
        self._newest = await self._git("rev-parse", "--verify", f"{NEWEST}^{{commit}}")
        above = [str(folder) for folder in PurePosixPath(DECISIONS_FOLDER).parents if folder.name]
        folders = await self._git("ls-tree", self._newest, "--", *above, DECISIONS_FOLDER)
        if any(not line.startswith("040000 tree ") for line in folders.splitlines()):
            # Git would put the folder in its place.
            raise RepoProblem(f"`{DECISIONS_FOLDER}` in the repo has to be a folder. There's a file or a link there.")
        files = await self._git("ls-tree", "-z", self._newest, "--", f"{DECISIONS_FOLDER}/")
        self._blobs = {}
        for file in filter(None, files.split("\0")):
            about, _, path = file.partition("\t")
            _, kind, blob = about.split()
            if kind == "blob" and path.endswith(".json"):
                self._blobs[path.removeprefix(f"{DECISIONS_FOLDER}/").removesuffix(".json")] = blob

    async def _commit(self, before: str, blobs: Mapping[str, str]) -> str:
        (self._folder / "index").unlink(missing_ok=True)
        files = "".join(f"100644 {blob}\t{DECISIONS_FOLDER}/{name}.json\0" for name, blob in blobs.items())
        await self._git("read-tree", before)
        await self._git("update-index", "--add", "-z", "--index-info", given=files)
        tree = await self._git("write-tree")
        try:
            return await self._git("commit-tree", tree, "-p", before, given=self._message(blobs))
        except _GitFailed:
            note = "git can't make a commit. Set `git config --global user.name` and `user.email` on this server."
            raise RepoProblem(note) from None

    def _message(self, names: Mapping[str, str]) -> str:
        """Only IDs, because GitHub acts on words such as `fixes #3`."""
        if len(names) > 1:
            return f"Save {len(names)} decisions\n\n" + "".join(f"- {name}\n" for name in sorted(names))
        (name,) = names
        return f"{'Update' if name in self._blobs else 'Save'} {name}\n"

    async def _push(self, commit: str, *options: str) -> None:
        to = f"{commit}:refs/heads/{self._branch}"
        await self._git("push", "--quiet", "--no-follow-tags", *options, "--", self._address, to)

    def _refused(self) -> RepoProblem:
        note = f"{self._address} doesn't take a push. Check that this server's git login may push to `{self._branch}`,"
        return RepoProblem(f"{note} without a pull request.")

    async def _git(self, *arguments: str, given: str = "") -> str:
        """What git prints. It can't ask for a password, because there's nobody to answer."""
        environment = {name: value for name, value in os.environ.items() if not _NOT_HANDED_ON.fullmatch(name)}
        environment |= {"GIT_DIR": str(self._folder), "LC_ALL": "C"}
        environment |= {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "SSH_ASKPASS_REQUIRE": "never"}
        try:
            process = await asyncio.create_subprocess_exec(
                *("git", "-c", "gc.auto=0", "-c", "maintenance.auto=false", *arguments),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._folder,
                env=environment,
                start_new_session=True,
            )
        except FileNotFoundError:
            raise RepoProblem("git isn't installed on this server.") from None
        try:
            async with asyncio.timeout(GIT_SECONDS):
                said, problem = await process.communicate(given.encode())
        except TimeoutError:
            log.warning("git %s took longer than %g seconds", arguments[0], GIT_SECONDS)
            raise _GitFailed("it took too long") from None
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):  # with the programs it has started
                    os.killpg(process.pid, signal.SIGKILL)
                await process.wait()
        if process.returncode:
            text = re.sub(r"//[^/\s@]+@", "//", problem.decode(errors="replace")).strip()
            log.warning("git %s failed: %s", arguments[0], text)
            raise _GitFailed(text)
        return said.decode(errors="replace").strip()

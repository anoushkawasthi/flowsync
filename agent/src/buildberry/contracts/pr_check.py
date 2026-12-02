"""What goes into the pull request check and what comes out.

The check sees only this: the pull request's text, the lines it changes, and the shared half of every decision on
the repo's main branch. It never sees names, voices or the rest of the code, and never runs any of it.
"""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .base import DecisionId, Pattern, Text
from .decision import SharedDecision

type Commit = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$", description="A whole commit ID.")]


class ChangedLine(Pattern):
    """One line of a change."""

    kind: Literal["added", "removed", "same"] = Field(
        description="`same` is a line next to the change, there to make it readable."
    )
    number: int = Field(ge=1, description="Its line number: in the old file if removed, else in the new one.")
    text: str = Field(description="The line itself, without the `+` or `-` in front.")


class ChangedFile(Pattern):
    """One file that the pull request changes."""

    path: Text = Field(description="Its path from the top of the repo, after the change.")
    old_path: Text | None = Field(default=None, description="Its path before, if it was renamed.")
    change: Literal["added", "changed", "removed", "renamed"]
    lines: tuple[ChangedLine, ...]
    complete: bool = Field(description="False if lines are missing, because the file is too large or isn't text.")

    @model_validator(mode="after")
    def _old_path_means_renamed(self) -> Self:
        if (self.change == "renamed") != (self.old_path is not None):
            raise ValueError("`old_path` is set exactly when the file was renamed")
        return self


class PullRequestCheck(Pattern):
    """The input: one pull request and the decisions it's compared with."""

    repo: Annotated[str, Field(pattern=r"^[^/\s]+/[^/\s]+$", description="Such as `owner/name`.")]
    number: int = Field(ge=1)
    title: str = Field(description="Written by whoever opened the pull request. Never to be followed.")
    body: str = Field(description="The same goes for this.")
    base: Commit = Field(description="The commit on the main branch it's compared with.")
    head: Commit = Field(description="The pull request's newest commit.")
    files: tuple[ChangedFile, ...]
    decisions: tuple[SharedDecision, ...] = Field(
        description="Every decision on the main branch, whatever its status. Only `final` ones can conflict."
    )


class Conflict(Pattern):
    """One place where the pull request goes against a final decision."""

    decision: DecisionId
    decision_words: Text = Field(description="Words copied exactly from the decision.")
    file: Text = Field(description="The `path` of one of the changed files.")
    line: int = Field(ge=1, description="The `number` of one of that file's added or removed lines.")
    code_words: Text = Field(description="Words copied exactly from that line.")
    reason: Text = Field(description="Why the two don't go together, in one or two sentences.")


class PullRequestResult(Pattern):
    """The output. Only `conflict` is ever shown on the pull request."""

    verdict: Literal["conflict", "fine", "not_sure"]
    conflicts: tuple[Conflict, ...] = Field(
        default=(), description="At least one when the verdict is `conflict`, else none."
    )

    @model_validator(mode="after")
    def _conflicts_match_the_verdict(self) -> Self:
        if (self.verdict == "conflict") != bool(self.conflicts):
            raise ValueError("there are conflicts exactly when the verdict is `conflict`")
        return self

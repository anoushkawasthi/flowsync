"""The written files: the schemas, the TypeScript types and the names."""

import json
import re
import subprocess
from pathlib import Path

import pytest

from buildberry.brand import brand
from buildberry.commands import contracts as command
from buildberry.places import CONTRACTS, REPO

NEW_PARTS = ("agent", "contracts", "site", "vscode", "meet-helper", "pr-check", "demo-project", "scripts")
CODE = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".css", ".sh", ""}


def files_of_the_new_parts() -> list[Path]:
    """What git has or would add, so nothing installed or built."""
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", *NEW_PARTS],
        cwd=REPO,
        check=True,
        capture_output=True,
        text=True,
    )
    return [path for name in listed.stdout.split("\0") if name and (path := REPO / name).is_file()]


def text_of(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def is_a_test(path: Path) -> bool:
    return "tests" in path.relative_to(REPO).parts or {".test", ".spec"} & set(path.suffixes) != set()


def test_a_file_that_is_out_of_date_fails_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "contracts"
    folder.mkdir()
    monkeypatch.setattr(command, "CONTRACTS", folder)
    monkeypatch.setattr(command, "written", lambda: {folder / "ts" / "index.ts": "new\n"})

    with pytest.raises(SystemExit, match=r"contracts/ts/index\.ts"):
        command.run(check=True)
    assert not (folder / "ts").exists()

    command.run()
    command.run(check=True)
    (folder / "ts" / "index.ts").write_text("old\n")
    with pytest.raises(SystemExit):
        command.run(check=True)


def test_every_pattern_is_in_both_files() -> None:
    types = (CONTRACTS / "ts" / "index.ts").read_text(encoding="utf-8")
    written = set(re.findall(r"^export (?:type|interface) (\w+)", types, re.MULTILINE))
    described = set()
    for file in command.FILES:
        described |= set(json.loads((CONTRACTS / f"{file}.schema.json").read_text())["$defs"])
    assert written == described
    assert {"SharedDecision", "Step", "ToPage", "FromPage", "SoundHello", "PullRequestCheck"} <= written


def test_the_five_names() -> None:
    names = brand()
    assert names.product.label is None
    parts = (names.agent, names.site, names.pr_check, names.extension)
    assert len({names.product.name, *(part.name for part in parts)}) == 5
    assert all(part.label for part in parts)


def test_the_names_are_spelled_out_only_in_the_brand_file() -> None:
    """Tests may say them, and so may text that isn't code: spoken words, prompts, word lists and manifests."""
    names = "|".join(name["name"] for name in json.loads(text_of(CONTRACTS / "brand.json")).values())
    spelled_out = [
        f"{path.relative_to(REPO)}: {found[0]}"
        for path in files_of_the_new_parts()
        if path.suffix in CODE and not is_a_test(path)
        if (found := re.findall(rf"\b(?:{names})\b", text_of(path)))
    ]
    assert not spelled_out, "Take the name from contracts/brand.json, and say what the thing is in comments."


def without_copied_names(path: Path) -> str:
    """The extension's manifest can't read the brand file, so `npm run brand` copies the names into it."""
    if path != REPO / "vscode" / "package.json":
        return text_of(path)
    manifest = json.loads(text_of(path))
    del manifest["contributes"]["viewsWelcome"][0]["contents"]
    return json.dumps(manifest)


def test_renaming_the_agent_is_one_line() -> None:
    """Its name may change, so outside the brand file only the made-up talk in the samples may say it."""
    name = brand().agent.name
    said_by = [CONTRACTS / "brand.json", *(CONTRACTS / "samples").rglob("*")]
    spelled_out = [
        str(path.relative_to(REPO))
        for path in files_of_the_new_parts()
        if path not in said_by
        and re.search(rf"(?<![A-Za-z]){name}(?![a-z])", f"{path.name}\n{without_copied_names(path)}")
    ]
    assert not spelled_out, "Take the agent's name from contracts/brand.json, in prompts and word lists too."


def says_the_old_name(text: str) -> bool:
    """The repo is still called that, so its address may say it."""
    old = "flow" + "sync"
    address = rf"(github\.com/[\w-]+/|(?<![\w-])anoushkawasthi/){old}"
    return old in re.sub(address, "", text, flags=re.I).lower()


def test_only_the_address_of_the_repo_may_say_the_old_name() -> None:
    old = "flow" + "sync"
    assert not says_the_old_name(f"https://github.com/anoushkawasthi/{old}/pulls")
    assert not says_the_old_name(f"uses: anoushkawasthi/{old}/pr-check@<commit>")
    assert not says_the_old_name(f"gh api repos/anoushkawasthi/{old}/commits/main")
    assert says_the_old_name(old)
    assert says_the_old_name(f"cd {old}/agent")
    assert says_the_old_name(f"uses: someone-else/{old}/pr-check@<commit>")
    assert says_the_old_name(f"uses: not-anoushkawasthi/{old}/pr-check@<commit>")
    assert says_the_old_name(f"anoushkawasthi/the-{old}")
    assert says_the_old_name(f"anoushkawasthi/{old}/{old}.json")


def test_the_old_name_is_nowhere_in_the_new_parts() -> None:
    found = [
        str(path.relative_to(REPO))
        for path in files_of_the_new_parts()
        if says_the_old_name(f"{path.name}\n{text_of(path)}")
    ]
    assert not found

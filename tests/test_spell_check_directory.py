"""End-to-end tests for spell_check_directory.py.

Each test runs the script the way a user does, on a temporary folder, with the
prompts answered automatically. They only look at the resulting files and the
words asked about, so they keep working if the script's internals change.

Tests marked ``known_bug`` describe the correct behaviour for a bug that is not
fixed yet. They show as "xfailed" today and "xpassed" once the bug is fixed; at
that point, delete the marker so the test guards against the bug coming back.
"""
import json
import re
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "spell_check_directory.py"


def known_bug(reason):
    # raises=AssertionError: a crash is a real failure, not the known bug.
    return pytest.mark.xfail(reason=reason, raises=AssertionError, strict=False)


@pytest.fixture
def check(tmp_path, monkeypatch, capsys):
    """Return a function that runs the script over tmp_path / "docs".

    ``corrections`` maps a lowercase misspelling to its replacement; any other
    word is ignored. The function returns the script's printed output.
    """
    (tmp_path / "docs").mkdir()
    config = tmp_path / "config.json"

    def run(*args, corrections=None, custom_dictionary=()):
        corrections = corrections or {}
        config.write_text(json.dumps({"custom_dictionary": list(custom_dictionary)}))
        current = {"word": None}
        output = []

        def answer(prompt=""):
            output.append(capsys.readouterr().out + prompt)
            found = re.findall(r"Misspelled word '(.+?)' found", output[-1])
            if found:
                current["word"] = found[-1].lower()
            if prompt.startswith("Action"):
                return "c" if current["word"] in corrections else "i"
            return corrections.get(current["word"], "")

        monkeypatch.setattr("builtins.input", answer)
        monkeypatch.setattr(sys, "argv", [
            str(SCRIPT), "--path", str(tmp_path / "docs"),
            "--config", str(config), *args,
        ])
        runpy.run_path(str(SCRIPT), run_name="__main__")
        output.append(capsys.readouterr().out)
        return "".join(output)

    return run


@pytest.fixture
def docs(tmp_path, check):
    return tmp_path / "docs"


# --- Behaviour that works today -------------------------------------------

def test_corrects_a_misspelled_word(check, docs):
    (docs / "a.txt").write_bytes(b"please recieve this\n")
    check(corrections={"recieve": "receive"})
    assert (docs / "a.txt").read_bytes() == b"please receive this\n"


def test_ignoring_a_word_leaves_the_file_unchanged(check, docs):
    (docs / "a.txt").write_bytes(b"please recieve this\n")
    assert "recieve" in check()
    assert (docs / "a.txt").read_bytes() == b"please recieve this\n"


def test_backup_holds_the_original(check, docs):
    (docs / "a.txt").write_bytes(b"please recieve this\n")
    check(corrections={"recieve": "receive"})
    assert (docs / "a.txt.bak").read_bytes() == b"please recieve this\n"


def test_custom_dictionary_words_are_not_flagged(check, docs):
    (docs / "a.txt").write_bytes(b"the frobnicator works\n")
    assert "Misspelled" not in check(custom_dictionary=["frobnicator"])


def test_only_requested_extensions_are_checked(check, docs):
    for name in ("a.txt", "b.md", "c.log"):
        (docs / name).write_bytes(b"recieve\n")
    check("--extensions", ".txt,.md", corrections={"recieve": "receive"})
    assert (docs / "a.txt").read_bytes() == b"receive\n"
    assert (docs / "b.md").read_bytes() == b"receive\n"
    assert (docs / "c.log").read_bytes() == b"recieve\n"


@pytest.mark.parametrize("args, expected", [
    ((), b"recieve\n"),
    (("--subdirs",), b"receive\n"),
])
def test_subfolders_are_checked_only_with_subdirs(check, docs, args, expected):
    (docs / "sub").mkdir()
    (docs / "sub" / "a.txt").write_bytes(b"recieve\n")
    check(*args, corrections={"recieve": "receive"})
    assert (docs / "sub" / "a.txt").read_bytes() == expected


def test_unix_line_endings_are_kept(check, docs):
    (docs / "a.txt").write_bytes(b"one recieve\ntwo\n")
    check(corrections={"recieve": "receive"})
    assert (docs / "a.txt").read_bytes() == b"one receive\ntwo\n"


# --- Known bugs -----------------------------------------------------------

@known_bug("a correction is applied inside longer words too")
def test_correction_replaces_whole_words_only(check, docs):
    (docs / "a.txt").write_bytes(b"teh road to tehran\n")
    check(corrections={"teh": "the"})
    assert (docs / "a.txt").read_bytes() == b"the road to tehran\n"


@known_bug("corrections to capitalized words are silently dropped")
def test_capitalized_word_is_corrected(check, docs):
    (docs / "a.txt").write_bytes(b"Recieve this\n")
    check(corrections={"recieve": "Receive"})
    assert (docs / "a.txt").read_bytes() == b"Receive this\n"


@known_bug("punctuation is treated as part of the word")
def test_punctuation_does_not_make_a_word_misspelled(check, docs):
    (docs / "a.txt").write_bytes(b"Hello, world. (Really!)\n")
    assert "Misspelled" not in check()


@known_bug("bytes that are not valid UTF-8 are overwritten")
def test_non_utf8_file_is_not_damaged(check, docs):
    original = "the café is open\n".encode("latin-1")
    (docs / "a.txt").write_bytes(original)
    check()
    assert (docs / "a.txt").read_bytes() == original


@known_bug("Windows line endings are converted to Unix ones")
def test_windows_line_endings_are_kept(check, docs):
    (docs / "a.txt").write_bytes(b"one recieve\r\ntwo\r\n")
    check(corrections={"recieve": "receive"})
    assert (docs / "a.txt").read_bytes() == b"one receive\r\ntwo\r\n"


@known_bug("a second run overwrites the backup of the original")
def test_second_run_keeps_the_original_backup(check, docs):
    original = b"please recieve this\n"
    (docs / "a.txt").write_bytes(original)
    check(corrections={"recieve": "receive"})
    check()
    # Any backup name is fine, as long as the original text survives.
    backups = [p.read_bytes() for p in docs.iterdir() if p.name != "a.txt"]
    assert original in backups


# --- README ---------------------------------------------------------------

def test_readme_commands_name_a_script_that_exists():
    root = SCRIPT.parent
    scripts = re.findall(r"^\s*python (\S+\.py)", (root / "README.md").read_text(encoding="utf-8"), re.M)
    assert SCRIPT.name in scripts
    assert [s for s in scripts if not (root / s).is_file()] == []


def test_script_runs_from_the_command_line(docs):
    (docs / "a.txt").write_bytes(b"all good here\n")
    subprocess.run(
        [sys.executable, SCRIPT.name, "--path", str(docs),
         "--extensions", ".txt,.md", "--subdirs", "--config", "config.json"],
        cwd=SCRIPT.parent, check=True, stdin=subprocess.DEVNULL, timeout=60,
    )

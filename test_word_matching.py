import sys

import pytest
from spellchecker import SpellChecker

import spell_check_directory


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Run the script on some files; returns their new text and the prompts shown."""
    def _run(texts, inputs=(), custom=()):
        for i, text in enumerate(texts):
            (tmp_path / f"{i}.txt").write_text(text, encoding="utf-8")
        config = tmp_path / "config.json"
        config.write_text('{"custom_dictionary": [%s]}' % ", ".join(f'"{w}"' for w in custom))
        monkeypatch.setattr(spell_check_directory.os, "listdir", lambda path: [f"{i}.txt" for i in range(len(texts))])
        monkeypatch.setattr(sys, "argv", ["prog", "--path", str(tmp_path), "--config", str(config)])
        replies, prompts = iter(inputs), []

        def fake_input(prompt):
            prompts.append(prompt)
            return next(replies)

        monkeypatch.setattr("builtins.input", fake_input)
        spell_check_directory.main()
        assert next(replies, None) is None, "not every reply was used"
        return [(tmp_path / f"{i}.txt").read_text(encoding="utf-8") for i in range(len(texts))], prompts
    return _run


@pytest.mark.parametrize("text", [
    "Hello, world! (Hello) \"hello\" 'hello'",
    "It's a dog's life, don\u2019t worry.",
    "a well-known 3rd file_name",
    "see https://exampel.com/teh or bob@exampel.com",
])
def test_no_prompt(run, text):
    assert run([text]) == ([text], [])


def test_custom_terms_with_punctuation(run):
    text = "We use (qwxjs.zq), Zqx++ and qwx-zqj."
    assert run([text], custom=["qwxjs.zq", "zqx++", "qwx-zqj"]) == ([text], [])


def test_fix_leaves_longer_words_alone(run):
    assert run(["tehran teh, Tehran"], ["c", "the"])[0] == ["tehran the, Tehran"]


@pytest.mark.parametrize("typed", ["receive", "Receive"])
def test_capitalization_is_preserved(run, typed):
    texts, prompts = run(["Recieve recieve RECIEVE"], ["c", typed])
    assert texts == ["Receive receive RECEIVE"]
    assert len(prompts) == 2


def test_typed_capitals_are_kept(run):
    assert run(["jonh Iphnoe"], ["c", "John", "c", "iPhone"])[0] == ["John iPhone"]


def test_suggestion(run):
    assert run(["Recieve"], ["r", "receive"])[0] == ["Receive"]


def test_ignored_word_is_asked_once_across_files(run):
    texts = ["qwxz, Qwxz\nqwxz\n", "QWXZ.\n"]
    assert run(texts, ["i"]) == (texts, ["Action [ignore (i), correct (c), replace with suggestion (r)]: "])


def test_unusable_answers_ask_again(run):
    assert run(["recieve"], ["x", "c", "", "r", "nope", "c", "receive"])[0] == ["receive"]

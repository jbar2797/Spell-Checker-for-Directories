import os
import re
import string
import argparse
from spellchecker import SpellChecker
from tqdm import tqdm
import json
from git import Repo

# Runs of letters, with inner apostrophes ("don't"). Tokens that contain digits
# or underscores ("3rd", "file_name") are not treated as words.
WORD_PATTERN = re.compile(r"(?<!\w)[^\W\d_]+(?:['\u2019][^\W\d_]+)*(?!\w)")
URL_OR_EMAIL_PATTERN = re.compile(r"\w+://|www\.|\S@\S+\.\w")
PUNCTUATION = string.punctuation + "\u2018\u2019\u201c\u201d\u2013\u2014\u2026"

def match_case(original, replacement):
    """Give replacement the capitalization of original, unless it has its own."""
    if replacement != replacement.lower():
        return replacement
    if len(original) > 1 and original.isupper():
        return replacement.upper()
    if original[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement

def ask_for_replacement(word, key, spell, file_path, line_num, line):
    """Ask what to do with a misspelled word. Returns None to leave it alone."""
    print(f"Misspelled word '{word}' found in {file_path} on line {line_num}: {line.strip()}")
    while True:
        action = input("Action [ignore (i), correct (c), replace with suggestion (r)]: ").strip().lower()
        if action in ('', 'i'):
            return None
        if action == 'c':
            correct = input(f"Enter correction for {word}: ").strip()
            if correct:
                return correct
        elif action == 'r':
            suggestions = spell.candidates(key)
            if not suggestions:
                print(f"No suggestions for '{word}'.")
                continue
            print(f"Suggestions: {', '.join(suggestions)}")
            choice = input("Enter your choice or leave blank to skip: ").strip()
            if not choice:
                return None
            if choice in suggestions:
                return choice
            print(f"'{choice}' is not one of the suggestions.")

def correct_line(line, line_num, file_path, spell, answers):
    """Return line with its misspelled words corrected.

    answers maps each lowercase word already asked about to its replacement, or
    to None if it was ignored. New answers are added to it.
    """
    def fix_word(match):
        word = match.group()
        key = word.lower().replace('\u2019', "'")
        if key in answers:
            replacement = answers[key]
            if replacement is None:
                return word
            fixed = match_case(word, replacement)
            print(f"Replaced '{word}' with '{fixed}' in {file_path} on line {line_num}, as answered earlier.")
            return fixed
        if not spell.unknown([key]):
            return word

        replacement = ask_for_replacement(word, key, spell, file_path, line_num, line)
        if replacement is None:
            answers[key] = None
            return word
        fixed = match_case(word, replacement)
        # "Receive" typed for "Recieve" only mirrors the word's own capital, so
        # a later "recieve" should still become "receive".
        if match_case(word, replacement.lower()) == replacement:
            replacement = replacement.lower()
        answers[key] = replacement
        return fixed

    def fix_token(match):
        token = match.group()
        # Whole tokens are looked up first so that custom dictionary terms such
        # as "node.js" or "C++" are not split up.
        if token in spell or token.strip(PUNCTUATION) in spell:
            return token
        if URL_OR_EMAIL_PATTERN.search(token):
            return token
        return WORD_PATTERN.sub(fix_word, token)

    return re.sub(r"\S+", fix_token, line)

def backup_file(file_path):
    backup_path = file_path + '.bak'
    with open(file_path, 'rb') as original, open(backup_path, 'wb') as backup:
        backup.write(original.read())

def check_and_correct_spelling(file_path, custom_dict, answers):
    spell = SpellChecker()
    spell.word_frequency.load_words(custom_dict)
    errors = {}

    with open(file_path, 'r', errors='replace') as f:
        lines = f.readlines()

    for line_num, line in enumerate(lines, 1):
        lines[line_num - 1] = correct_line(line, line_num, file_path, spell, answers)

    with open(file_path, 'w', errors='replace') as f:
        f.writelines(lines)

    return errors

def main():
    parser = argparse.ArgumentParser(description="Spell Checker for Directories")
    parser.add_argument('--path', type=str, default='.', help='Directory path to check')
    parser.add_argument('--extensions', type=str, default='.txt', help='Comma separated file extensions to check')
    parser.add_argument('--subdirs', action='store_true', help='Include subdirectories')
    parser.add_argument('--config', type=str, default='config.json', help='Path to the configuration file')
    
    args = parser.parse_args()

    # Load configuration
    config = {}
    if os.path.exists(args.config):
        with open(args.config, 'r') as config_file:
            config = json.load(config_file)

    custom_dict = config.get('custom_dictionary', [])
    git_commit = config.get('git_commit', False)

    files_to_check = []
    if args.subdirs:
        for dirpath, _, filenames in os.walk(args.path):
            for file in filenames:
                if file.endswith(tuple(args.extensions.split(','))):
                    files_to_check.append(os.path.join(dirpath, file))
    else:
        for file in os.listdir(args.path):
            if os.path.isfile(os.path.join(args.path, file)) and file.endswith(tuple(args.extensions.split(','))):
                files_to_check.append(os.path.join(args.path, file))

    answers = {}  # Remembered for the whole run, across files
    for file in tqdm(files_to_check, desc="Processing files"):
        backup_file(file)  # Backup original file
        check_and_correct_spelling(file, custom_dict, answers)

    # Git Integration
    if git_commit:
        try:
            repo = Repo(args.path)
            repo.git.add(update=True)
            repo.index.commit("Auto commit after spell check.")
            print("Committed the changes to the repository.")
        except:
            print("Failed to commit changes. Ensure the directory is a git repository.")

if __name__ == '__main__':
    main()

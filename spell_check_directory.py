import codecs
import io
import os
import argparse
from spellchecker import SpellChecker
from tqdm import tqdm
import json
from git import Repo

def backup_file(file_path):
    # Keep an existing backup: it holds the original from an earlier run
    backup_path = file_path + '.bak'
    if os.path.lexists(backup_path):
        return
    with open(file_path, 'rb') as original, open(backup_path, 'xb') as backup:
        backup.write(original.read())

def decode_text(data):
    """Return (text, encoding, bom) such that bom + text.encode(encoding) == data.

    Returns None if the data does not look like text.
    """
    for bom, encoding in ((codecs.BOM_UTF8, 'utf-8'),
                          (codecs.BOM_UTF16_LE, 'utf-16-le'),
                          (codecs.BOM_UTF16_BE, 'utf-16-be')):
        if data.startswith(bom):
            candidates = [(bom, encoding)]
            break
    else:
        # latin-1 maps every byte, so any file without a BOM can be decoded
        candidates = [(b'', 'utf-8'), (b'', 'cp1252'), (b'', 'latin-1')]

    for bom, encoding in candidates:
        try:
            text = data[len(bom):].decode(encoding)
        except UnicodeDecodeError:
            continue
        return None if '\0' in text else (text, encoding, bom)
    return None

def check_and_correct_spelling(file_path, spell):
    """Check one file interactively. Return True if a correction was saved."""
    with open(file_path, 'rb') as f:
        decoded = decode_text(f.read())
    if decoded is None:
        print(f"Skipped {file_path}: it does not look like a text file.")
        return False
    text, encoding, bom = decoded
    # newline='' keeps each line's own ending
    lines = io.StringIO(text, newline='').readlines()

    for line_num, line in enumerate(lines, 1):
        words = line.split()
        misspelled = spell.unknown(words)
        if misspelled:
            for word in misspelled:
                print(f"Misspelled word '{word}' found in {file_path} on line {line_num}: {line.strip()}")
                action = input("Action [ignore (i), correct (c), replace with suggestion (r)]: ")
                if action == 'c':
                    correct = input(f"Enter correction for {word}: ")
                    lines[line_num - 1] = lines[line_num - 1].replace(word, correct)
                elif action == 'r':
                    suggestions = spell.candidates(word)
                    if suggestions:
                        print(f"Suggestions: {', '.join(suggestions)}")
                        choice = input("Enter your choice or leave blank to skip: ")
                        if choice in suggestions:
                            lines[line_num - 1] = lines[line_num - 1].replace(word, choice)

    corrected = ''.join(lines)
    if corrected == text:
        return False

    # Encode before opening the file, so a failure cannot leave it truncated
    try:
        data = bom + corrected.encode(encoding)
    except UnicodeEncodeError as e:
        print(f"Corrections to {file_path} were not saved: "
              f"{e.object[e.start:e.end]!r} cannot be written as {encoding}.")
        return False

    backup_file(file_path)
    with open(file_path, 'wb') as f:
        f.write(data)
    return True

def commit_files(path, files):
    """Commit only the given files, leaving other changes as they are."""
    repo = Repo(path)
    root = os.path.realpath(repo.working_tree_dir)
    tracked = set(repo.git.ls_files('-z').split('\0'))
    pathspecs = []
    for file in files:
        file = os.path.realpath(file)
        if os.path.commonprefix([root + os.sep, file]) != root + os.sep:
            continue
        name = os.path.relpath(file, root).replace(os.sep, '/')
        if name in tracked:
            pathspecs.append(':(top,literal)' + name)
    if not pathspecs:
        print("No corrected files are tracked by git, so nothing was committed.")
        return
    repo.git.commit('--only', '-m', "Auto commit after spell check.", '--', *pathspecs)
    print("Committed the changes to the repository.")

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

    # Loading the dictionary is slow, so do it once and share it between files
    spell = SpellChecker()
    spell.word_frequency.load_words(custom_dict)

    corrected_files = []
    for file in tqdm(files_to_check, desc="Processing files"):
        if check_and_correct_spelling(file, spell):
            corrected_files.append(file)

    # Git Integration
    if git_commit and corrected_files:
        try:
            commit_files(args.path, corrected_files)
        except Exception as e:
            print(f"Failed to commit changes. Ensure the directory is a git repository. ({e!r})")

if __name__ == '__main__':
    main()

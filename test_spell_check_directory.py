"""Run with: python -m unittest"""
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

import spell_check_directory as scd


class SafeWriteTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'docs'
        self.root.mkdir()
        self.config = self.root.parent / 'config.json'

    def write(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return path

    def run_checker(self, corrections=None, git_commit=False):
        """Correct the given words and ignore every other prompt."""
        corrections = corrections or {}
        self.config.write_text(json.dumps({'git_commit': git_commit}))

        def answer(prompt=''):
            if prompt.startswith('Enter correction for '):
                word = prompt[len('Enter correction for '):].rstrip(': ')
                return corrections[word]
            flagged = out.getvalue().rsplit("Misspelled word '", 1)[-1]
            return 'c' if flagged.split("'", 1)[0] in corrections else 'i'

        argv = ['prog', '--path', str(self.root), '--config', str(self.config)]
        out = StringIO()
        with mock.patch('sys.argv', argv), mock.patch('builtins.input', answer), \
                redirect_stdout(out), redirect_stderr(StringIO()):
            scd.main()
        return out.getvalue()

    def git(self, *args):
        return subprocess.run(
            ['git', '-C', str(self.root), *args],
            check=True, capture_output=True, text=True).stdout

    def init_repo(self):
        self.git('init', '-q')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.com')
        self.git('config', 'commit.gpgsign', 'false')
        self.git('config', 'core.autocrlf', 'false')
        self.git('add', '.')
        self.git('commit', '-qm', 'start')

    def test_uncorrected_files_are_untouched(self):
        samples = {
            'utf8.txt': 'the café\n'.encode(),
            'latin1.txt': 'the café\n'.encode('latin-1'),
            'undefined_in_cp1252.txt': b'the \x81\x8d\xff house\n',
            'crlf.txt': b'the house\r\nthe wrold\r\n',
            'mixed.txt': b'the\r\nhouse\nthe\rhouse',
            'bom.txt': b'\xef\xbb\xbfthe house\r\n',
            'utf16.txt': 'the wrold\r\n'.encode('utf-16'),
            'binary.txt': b'the\x00wrold\xff\n',
            'empty.txt': b'',
        }
        for name, data in samples.items():
            self.write(name, data)
            os.utime(self.root / name, (1, 1))
        self.run_checker()
        for name, data in samples.items():
            with self.subTest(name):
                self.assertEqual((self.root / name).read_bytes(), data)
                self.assertEqual((self.root / name).stat().st_mtime, 1)
        self.assertEqual(list(self.root.glob('*.bak')), [])

    def test_correction_keeps_encoding_and_line_endings(self):
        text = 'the café\r\nthe wrold\nthe house\rthe house'
        encodings = {
            'utf-8': b'', 'cp1252': b'', 'utf-8-sig': b'',
            'utf-16-le': b'\xff\xfe', 'utf-16-be': b'\xfe\xff',
        }
        for encoding, bom in encodings.items():
            self.write(encoding + '.txt', bom + text.encode(encoding))
        self.run_checker({'wrold': 'world'})
        fixed = text.replace('wrold', 'world')
        for encoding, bom in encodings.items():
            with self.subTest(encoding):
                path = self.root / (encoding + '.txt')
                self.assertEqual(path.read_bytes(), bom + fixed.encode(encoding))
                self.assertEqual(Path(str(path) + '.bak').read_bytes(),
                                 bom + text.encode(encoding))

    def test_unencodable_correction_leaves_file_alone(self):
        data = 'the café wrold\n'.encode('cp1252')
        path = self.write('a.txt', data)
        out = self.run_checker({'wrold': '世界'})
        self.assertEqual(path.read_bytes(), data)
        self.assertFalse(Path(str(path) + '.bak').exists())
        self.assertIn('not saved', out)

    def test_first_backup_is_kept(self):
        path = self.write('a.txt', b'the wrold and the huose\n')
        self.run_checker({'wrold': 'world'})
        self.run_checker({'huose': 'house'})
        self.assertEqual(path.read_bytes(), b'the world and the house\n')
        self.assertEqual(Path(str(path) + '.bak').read_bytes(),
                         b'the wrold and the huose\n')

    def test_only_corrected_files_are_committed(self):
        self.write('fix[1].txt', b'the wrold\n')
        self.write('fix1.txt', b'the house\n')
        self.write('staged.py', b'x = 1\n')
        self.write('unstaged.py', b'y = 1\n')
        self.init_repo()
        self.write('fix1.txt', b'the house and\n')
        self.write('staged.py', b'x = 2\n')
        self.git('add', 'staged.py')
        self.write('unstaged.py', b'y = 2\n')
        self.write('untracked.txt', b'the wrold\n')
        self.run_checker({'wrold': 'world'}, git_commit=True)
        self.assertEqual(
            self.git('show', '--name-only', '--format=', 'HEAD').split(),
            ['fix[1].txt'])
        self.assertEqual(
            self.git('diff', '--cached', '--name-only').split(), ['staged.py'])

    def test_no_commit_without_corrections(self):
        self.write('a.txt', b'the house\n')
        self.write('b.py', b'x = 1\n')
        self.init_repo()
        self.write('b.py', b'x = 2\n')
        self.run_checker(git_commit=True)
        self.assertEqual(self.git('rev-list', '--count', 'HEAD').strip(), '1')


if __name__ == '__main__':
    unittest.main()

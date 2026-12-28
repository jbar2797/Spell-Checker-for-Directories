"""Time spell_check_directory.py over a folder of small text files.

    python benchmark.py              # 100 files, 3 runs
    python benchmark.py --files 500 --runs 1

Each run starts the script from scratch on freshly written, identical files and
answers "ignore" to every prompt, so times from two versions can be compared.
"""
import argparse
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "spell_check_directory.py"
TEXT = (
    "the quick brown fox jumps over the lazy dog\n"
    "this is a small file with some simple words in it\n"
    "please recieve this short note about the weather\n"
    "we will walk to the river and look at the water\n"
)


def time_run(file_count):
    with tempfile.TemporaryDirectory() as folder:
        for number in range(file_count):
            Path(folder, f"file_{number:05}.txt").write_text(TEXT, encoding="utf-8")
        command = [sys.executable, str(SCRIPT), "--path", folder,
                   "--config", str(Path(folder, "no-config.json"))]
        # More "ignore" answers than there are words, so prompts never run out.
        answers = "i\n" * (file_count * len(TEXT.split()))
        start = time.perf_counter()
        result = subprocess.run(command, input=answers, text=True, capture_output=True)
        elapsed = time.perf_counter() - start
    if result.returncode != 0:
        sys.exit(f"The spell checker failed:\n{result.stderr}")
    return elapsed


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main():
    parser = argparse.ArgumentParser(description="Time the spell checker over many small files")
    parser.add_argument("--files", type=positive_int, default=100, help="Number of files (default 100)")
    parser.add_argument("--runs", type=positive_int, default=3, help="Number of timed runs (default 3)")
    args = parser.parse_args()

    times = []
    for number in range(1, args.runs + 1):
        times.append(time_run(args.files))
        print(f"Run {number}: {times[-1]:.2f} s", flush=True)
    median = statistics.median(times)
    print(f"Median: {median:.2f} s for {args.files} files ({median / args.files * 1000:.1f} ms per file)")


if __name__ == "__main__":
    main()

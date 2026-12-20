import glob
import math
import os
import statistics

DOCS_DIR = os.path.join(os.path.dirname(__file__), "..", "docs")


def estimate_tokens(text: str) -> int:
    """Lightweight token approximation (~4 chars/token)."""
    if not text:
        return 0
    return math.ceil(len(text) / 4)


def main() -> None:
    files = sorted(glob.glob(os.path.join(DOCS_DIR, "*.md")))
    if not files:
        print("No Markdown files found in docs/. Run main.py first.")
        return

    tokens = []
    for path in files:
        with open(path, "r", encoding="utf-8") as f:
            tokens.append(estimate_tokens(f.read()))

    n = len(tokens)
    q1, median, q3 = statistics.quantiles(tokens, n=4) if n >= 2 else (tokens[0], tokens[0], tokens[0])
    p90 = statistics.quantiles(tokens, n=10)[8] if n >= 2 else tokens[0]

    print(f"Files  : {n}")
    print(f"Min    : {min(tokens)} | Max: {max(tokens)}")
    print(f"Median : {int(median)} | Mean: {int(statistics.mean(tokens))}")
    print(f"P25/P75: {int(q1)} / {int(q3)} | P90: {int(p90)}")
    print(f"<=500  : {sum(t <= 500 for t in tokens)}/{n}")
    print(f"500-2k : {sum(500 <= t <= 2000 for t in tokens)}/{n}")
    print(f">2000  : {sum(t > 2000 for t in tokens)}/{n}")


if __name__ == "__main__":
    main()


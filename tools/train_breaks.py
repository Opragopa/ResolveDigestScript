"""Run from the repo root: python -m tools.train_breaks .test-tmp/ud"""
from collections import Counter
import json
import math
from pathlib import Path
import random
import sys

from resolve_digest.typography import MODEL, features, is_link


def examples(path):
    for sentence in path.read_text(encoding="utf-8").split("\n\n"):
        rows = [line.split("\t") for line in sentence.splitlines() if line.split("\t")[0].isdigit()]
        words = [""] + [row[1].lower() for row in rows] + [""]
        for i, row in enumerate(rows, 1):
            yield (words[i], words[i-1], words[i+1]), int(row[3] in ("ADP", "CCONJ", "SCONJ"))


def train(data):
    counts = Counter(x[0] for x, y in data if y)
    samples = [(features(*x), y) for x, y in data if counts[x[0]] >= 3]
    weights = Counter()
    rng = random.Random(42)
    for epoch in range(12):
        rng.shuffle(samples)
        for keys, label in samples:
            prob = 1 / (1 + math.exp(-sum(weights[k] for k in keys)))
            for key in keys:
                weights[key] += 0.3 / (epoch + 1)**0.5 * (label - prob - 0.001 * weights[key])
    return {k: round(v, 4) for k, v in sorted(weights.items()) if abs(v) >= 0.04}


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    weights = train(list(examples(directory / "train.conllu")))
    record = {"source": "UD Russian GSD r2.17, Google and UD contributors",
              "url": "https://github.com/UniversalDependencies/UD_Russian-GSD/tree/r2.17",
              "license": "https://creativecommons.org/licenses/by-sa/4.0/",
              "weights": weights}
    MODEL.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    for split in ("dev", "test"):
        results = [(is_link(*x, weights), y) for x, y in examples(directory / (split + ".conllu"))]
        tp = sum(p and y for p, y in results)
        print(split, len(results), tp, "precision", tp/sum(p for p, y in results),
              "recall", tp/sum(y for p, y in results))

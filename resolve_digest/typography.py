"""Offline Russian word-boundary decisions. Never rewrite editorial wording."""
import json
import re
from functools import lru_cache
from pathlib import Path

MODEL = Path(__file__).with_name("ru_breaks.json")
NBSP = "\u00a0"
WORD = re.compile(r"[А-Яа-яЁё]+(?:-[А-Яа-яЁё]+)*|[A-Za-z]+|\d+|[^\s]")
ALWAYS_RIGHT = set(
    "в во к ко с со у о об обо от до на за по из изо из-за из-под для без над под "
    "перед при про через между и а но или да ни не".split()
)
LEFT = {"же", "ли", "бы", "б", "ж"}
UNITS = set("г гг лет год года году годы кг мг км м см мм ч мин сек тыс млн млрд руб баллов "
            "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split())


def features(word, prev, following):
    """Same features at training and inference, without storing whole sentences."""
    def kind(token):
        if not token:
            return "#"
        if token.isdigit():
            return "0"
        if not token.isalpha():
            return token[:1]
        return token[-2:]
    return (word, "L:" + kind(prev), "R:" + kind(following),
            word + ":L:" + kind(prev), word + ":R:" + kind(following))


@lru_cache(maxsize=1)
def model():
    return json.loads(MODEL.read_text(encoding="utf-8"))["weights"]


def is_link(word, prev, following, weights):
    return word in weights and sum(weights.get(f, 0) for f in features(word, prev, following)) > 0


def _paragraph(line, weights):
    tokens = list(WORD.finditer(line))
    words = [m.group().lower() for m in tokens]
    changes = []
    for i, (a, b) in enumerate(zip(tokens, tokens[1:])):
        spaces = line[a.end():b.start()]
        if not spaces or not all(ch in " \t" for ch in spaces):
            continue
        left, right = words[i:i+2]
        prev = words[i-1] if i else ""
        if i and tokens[i-1].end() == a.start() and prev[-1:].isalnum() and left.isalpha():
            continue
        initial = (left == "." and len(prev) == 1 and tokens[i-1].group().isupper()
                   and b.group()[0].isupper())
        abbreviation = left == "." and prev in ("им", "ул", "акад", "проф", "рис", "стр")
        number = left.isdigit() and (right in UNITS or right in ("%", "‰", "₽", "°")
                                     or (right.isdigit() and len(right) == 3))
        link = left in ALWAYS_RIGHT or is_link(left, prev, right, weights)
        if (initial or abbreviation or number or left in ("№", "§")
                or (right in LEFT and left not in (",", ";", ":"))
                or right == "—"
                or (link and (right[0].isalnum() or right in ("«", "„", "(", "№")))):
            changes.append((a.end(), b.start()))
    for start, end in reversed(changes):
        line = line[:start] + NBSP + line[end:]
    return line


def prevent_hanging_russian_prepositions(text):
    weights = model()
    return "\n".join(_paragraph(line, weights) for line in text.split("\n"))

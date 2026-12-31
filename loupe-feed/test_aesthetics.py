#!/usr/bin/env python3
"""The aesthetics list reads cleanly, and a name leads to one aesthetic only."""
from embed_aesthetics import NAMES, WORDS, parse_names, parse_words

names = parse_names(NAMES.read_text(encoding="utf-8"))
words = parse_words(WORDS.read_text(encoding="utf-8"))
every = [n["name"].lower() for n in names] + [a for n in names for a in n["also"]]
assert len(every) == len(set(every)), "a name is used twice"
assert len(names) >= 100, len(names)
assert 12 <= sum(n["first"] for n in names) <= 30
assert len(words) >= 250, len(words)
assert all(len(n["name"]) <= 22 for n in names), [n["name"] for n in names if len(n["name"]) > 22]
for bad in ("One | two", "A | b |", "A | b | c\nA | d | e"):
    try:
        parse_names(bad)
    except ValueError:
        continue
    raise AssertionError(f"accepted: {bad}")
print(f"ok: {len(names)} aesthetics, {len(every)} names, {len(words)} words")

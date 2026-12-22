#!/usr/bin/env python3
"""Fill a grid with real, cluable words.

    python3 scripts/fill.py grid.json -o filled.json
    python3 scripts/fill.py grid.json --seed ROMANCE --seed GARLAND
    python3 scripts/fill.py filled.json --drop 5A --drop 3D -o reworked.json

This is a constraint satisfaction problem and is solved as one. Asking a model
to guess words that fit produces words that nearly fit; a search either finds a
grid where every crossing agrees or reports honestly that it could not.

Three things do most of the work:

  most constrained first  the slot with fewest candidates is filled next, so
                          the search fails fast rather than deep.
  band order              common words are tried before obscure ones, so a
                          grid only reaches for ECU or IMMIX where it must.
  letter checking         after placing a word, every word that needs a letter
                          its crossing can no longer supply is dropped, and so
                          on outwards until nothing changes. A dead end shows
                          at once instead of several words later.
"""

import argparse
import json
import os
import random
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import puzzle as puzzle_mod
from wordlist import COMMON, EXTENDED, WordList

# Nodes searched before starting over with a new shuffle. A bad early word can
# trap the search in a corner it would take hours to exhaust; the limit doubles
# each time, so a search that needs the depth still gets it.
RESTART_NODES = 200

OUT_OF_BUDGET = "budget exhausted before a fill was found"


class Result:
    def __init__(self, ok, entries=None, reason=None, stats=None):
        self.ok, self.entries, self.reason = ok, entries, reason
        self.stats = stats or {}


def slot_cells(slot):
    return list(slot.squares())


def fill(pz, words, fixed=None, max_band=EXTENDED, seed=None,
         node_budget=200000, time_budget=30.0):
    """Search for a fill. `fixed` maps slot keys to words already placed."""
    rng = random.Random(seed)
    slots = dict(pz.slots)
    cells = {key: slot_cells(slot) for key, slot in slots.items()}

    letters = {}
    placed = {}
    for key, word in (fixed or {}).items():
        word = word.upper()
        if key not in slots:
            return Result(False, reason=f"no slot {key[0]}{key[1][0].upper()} to seed")
        if len(word) != slots[key].length:
            return Result(False, reason=(
                f"seed {word} is {len(word)} letters but "
                f"{key[0]}{key[1][0].upper()} holds {slots[key].length}"))
        if word in placed.values():
            return Result(False, reason=f"{word} is already in the grid")
        for (r, c), letter in zip(cells[key], word):
            if letters.get((r, c), letter) != letter:
                return Result(False, reason=f"seeds disagree at ({r},{c})")
            letters[(r, c)] = letter
        placed[key] = word

    counters = {"nodes": 0}
    deadline = time.time() + time_budget

    # Each open slot's candidates are one integer, a bit per word, so narrowing
    # a slot is an AND. `crossings` links a slot's squares to the slots they
    # share, which is how a letter ruled out in one is ruled out in the other.
    open_slots = [key for key in slots if key not in placed]
    masks = {key: words.letter_masks(slots[key].length, max_band)
             for key in open_slots}
    owners = {}
    for key in open_slots:
        for position, cell in enumerate(cells[key]):
            owners.setdefault(cell, []).append((key, position))
    crossings = {key: [] for key in open_slots}
    for shared in owners.values():
        if len(shared) == 2:
            (a, i), (b, j) = shared
            crossings[a].append((i, b, j))
            crossings[b].append((j, a, i))

    # How often each slot has run out of words. Those get filled early after a
    # restart, while there is still room to move.
    trouble = dict.fromkeys(open_slots, 1)

    def narrow(domains, changed):
        """Drop every word that needs a letter its crossing cannot supply."""
        queue = list(changed)
        while queue:
            key = queue.pop()
            domain = domains[key]
            for position, other, there in crossings[key]:
                if other not in domains:
                    continue
                allowed = 0
                for letter, mask in masks[key][position].items():
                    if domain & mask:
                        allowed |= masks[other][there].get(letter, 0)
                smaller = domains[other] & allowed
                if smaller != domains[other]:
                    if not smaller:
                        trouble[other] += 1
                        return False
                    domains[other] = smaller
                    if other not in queue:
                        queue.append(other)
        return True

    def search(domains, chosen, limit):
        if not domains:
            placed.update(chosen)
            return True
        counters["nodes"] += 1
        if counters["nodes"] > node_budget or time.time() > deadline:
            return "budget"
        if counters["nodes"] > limit:
            return "restart"

        # Most constrained first, weighted by past trouble.
        best = min(domains, key=lambda key:
                   bin(domains[key]).count("1") / trouble[key])
        length = slots[best].length
        candidates = words.from_mask(length, domains[best])
        rng.shuffle(candidates)
        candidates.sort(key=words.band)  # stable, so shuffled within a band
        for word in candidates:
            after = dict(domains)
            del after[best]
            bit = words.bit(word)
            for key in after:
                if slots[key].length == length:
                    after[key] &= ~bit  # no word twice
            changed = []
            for position, other, there in crossings[best]:
                if other in after:
                    after[other] &= masks[other][there].get(word[position], 0)
                    changed.append(other)
            if all(after.values()) and narrow(after, changed):
                outcome = search(after, {**chosen, best: word}, limit)
                if outcome:
                    return outcome
        return False

    start = {}
    for key in open_slots:
        domain = words.full_mask(slots[key].length, max_band)
        for position, cell in enumerate(cells[key]):
            if cell in letters:
                domain &= masks[key][position].get(letters[cell], 0)
        for word in placed.values():
            if len(word) == slots[key].length and words.contains(word):
                domain &= ~words.bit(word)
        start[key] = domain

    outcome = False
    if all(start.values()) and narrow(start, open_slots):
        limit = RESTART_NODES
        outcome = "restart"
        while outcome == "restart":
            outcome = search(start, {}, counters["nodes"] + limit)
            limit *= 2
    if outcome == "budget":
        return Result(False, reason=OUT_OF_BUDGET, stats=dict(counters))
    if outcome is not True:
        around = " around the words already placed" if fixed else ""
        return Result(False, reason="no fill exists for this grid and word list"
                      + around, stats=dict(counters))

    bands = [words.band(w) for w in placed.values()]
    return Result(True, entries=dict(placed), stats={
        "nodes": counters["nodes"],
        "entries": len(placed),
        "common": sum(1 for b in bands if b == COMMON),
        "extended": sum(1 for b in bands if b == EXTENDED),
    })


def solve(pz, words, fixed=None, seed=None, **budget):
    """Try the common band alone before allowing obscure words in."""
    attempts = []
    for band in (COMMON, EXTENDED):
        result = fill(pz, words, fixed=fixed, max_band=band, seed=seed, **budget)
        attempts.append((band, result))
        if result.ok:
            return result
    return attempts[-1][1]


def document(pz, entries):
    """The filled grid as a puzzle document — grid and answers, no clues yet."""
    doc = json.loads(json.dumps(pz.doc))
    before = {(e["number"], e["direction"]): e for e in doc.get("entries", [])}
    out = []
    for (number, direction), word in sorted(entries.items(),
                                            key=lambda kv: (kv[0][1], kv[0][0])):
        kept = before.get((number, direction))
        if kept and puzzle_mod.grid_fill(kept).upper() == word:
            out.append(kept)  # its clue still stands
            continue
        slot = pz.slots[(number, direction)]
        out.append({
            "number": number, "direction": direction,
            "row": slot.row, "col": slot.col,
            "answer": word, "enumeration": str(len(word)),
            "provenance": {"stage": "full-fill", "revisions": 0},
        })
    doc["entries"] = out
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("grid", help="a puzzle document; its entries seed the fill")
    parser.add_argument("-o", "--out")
    parser.add_argument("--seed", action="append", default=[], metavar="WORD",
                        help="a word to place, tried in the slots that fit it")
    parser.add_argument("--drop", action="append", default=[], metavar="SLOT",
                        help="clear this entry before filling, e.g. 5A or 3D")
    parser.add_argument("--random-seed", type=int, default=None)
    parser.add_argument("--time-budget", type=float, default=30.0,
                        help="seconds to search each word band (default 30)")
    args = parser.parse_args()

    pz = puzzle_mod.load(args.grid)
    problems = puzzle_mod.check_grid(pz)
    if problems:
        print("the grid does not validate; fix it before filling:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    dropped = {d.strip().upper() for d in args.drop}
    # A dropped entry goes entirely, or its old clue could come back with it.
    pz.doc["entries"] = [
        e for e in pz.doc.get("entries", [])
        if f"{e['number']}{e['direction'][0].upper()}" not in dropped]
    fixed = {}
    for entry in pz.doc["entries"]:
        fixed[(entry["number"], entry["direction"])] = puzzle_mod.grid_fill(entry)

    words = WordList()
    seeds = [seed.strip().upper() for seed in args.seed]
    for n, word in enumerate(seeds):
        if not re.fullmatch("[A-Z]+", word):
            print(f"seed {word!r} must be letters A-Z only", file=sys.stderr)
            return 1
        if word in seeds[:n] or word in fixed.values():
            print(f"seed {word} is already in the grid; drop it", file=sys.stderr)
            return 1
    if seeds:
        fixed, stuck = seed_words(pz, words, seeds, fixed)
        if stuck:
            size = len(stuck)
            count = sum(1 for slot in pz.slots.values() if slot.length == size)
            print(f"no free slot can take {stuck}: entries of {size} "
                  f"letters in this grid: {count}. Redraw it with another --random-seed, or "
                  "drop a seed word.", file=sys.stderr)
            return 1

    result = solve(pz, words, fixed=fixed, seed=args.random_seed,
                   time_budget=args.time_budget)
    if not result.ok:
        print(f"no fill: {result.reason}", file=sys.stderr)
        print(f"  searched {result.stats.get('nodes', 0):,} nodes", file=sys.stderr)
        return 1

    stats = result.stats
    unlisted = stats["entries"] - stats["common"] - stats["extended"]
    band = ("common only" if stats["common"] == stats["entries"] else
            "common + extended" if stats["extended"] else "common + unlisted")
    print(f"filled {stats['entries']} entries ({band}): "
          f"{stats['common']} common, {stats['extended']} extended, "
          + (f"{unlisted} not in the word list, " if unlisted else "") +
          f"{stats['nodes']:,} nodes")

    doc = document(pz, result.entries)
    if args.out:
        directory = os.path.dirname(os.path.abspath(args.out))
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(args.out, "w") as fh:
            json.dump(doc, fh, indent=2); fh.write("\n")
        print(f"wrote {args.out}")
    else:
        json.dump(doc, sys.stdout, indent=2); print()
    return 0


def seed_words(pz, words, seeds, fixed):
    """Place each seed word in the first free slot not ruled out for it.

    Returns the placements and, if one would not go anywhere, that word.
    """
    placed = dict(fixed)
    for word in seeds:
        for key, slot in sorted(pz.slots.items()):
            if key in placed or slot.length != len(word):
                continue
            trial = dict(placed)
            trial[key] = word
            probe = fill(pz, words, fixed=trial, max_band=EXTENDED,
                         node_budget=0)
            # No nodes: this only asks whether the word is ruled out here.
            if not probe.ok and probe.reason != OUT_OF_BUDGET:
                continue
            placed = trial
            break
        else:
            return placed, word
    return placed, None


if __name__ == "__main__":
    sys.exit(main())

"""The word list, and fast answers to "what fits here?".

The fill asks the same question thousands of times per grid, so the answer has
to be cheap. Words are bucketed by length, and a set of them is one integer with
a bit per word. Which words have an E in fourth place is then a stored mask, and
narrowing a slot is an AND.

Masks are built per length on first use. A puzzle touches a handful of lengths,
so paying for all thirteen up front would be waste.
"""

import os

DATA = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"
)

# Lower is better. The fill tries a whole band before reaching into the next,
# so a grid only uses obscure words where it genuinely has no choice.
COMMON, EXTENDED = 0, 1
BAND_FILES = [("common", "words-common.txt"), ("extended", "words-extended.txt")]
BAND_NAMES = ["common", "extended"]


class WordList:
    def __init__(self, data_dir=DATA, max_band=EXTENDED):
        self.data_dir = data_dir
        self.max_band = max_band
        self._words = {}     # length -> [word, ...], common band first
        self._bands = {}     # length -> [band, ...] parallel to _words
        self._band_of = {}   # word -> band
        self._masks = {}     # (length, max band) -> letter masks per position
        self._place = {}     # length -> {word: its bit}
        self._load()

    def _load(self):
        for band, filename in BAND_FILES[: self.max_band + 1]:
            path = os.path.join(self.data_dir, filename)
            with open(path) as fh:
                for line in fh:
                    if line.startswith("#"):
                        continue
                    word = line.strip().upper()
                    if not word:
                        continue
                    index = BAND_NAMES.index(band)
                    self._band_of[word] = index
        for word, band in sorted(self._band_of.items(), key=lambda kv: (kv[1], kv[0])):
            self._words.setdefault(len(word), []).append(word)
            self._bands.setdefault(len(word), []).append(band)

    # ------------------------------------------------------------ bit masks
    # Bit N is the Nth word of that length. Common words come first in each
    # bucket, so a band is just a prefix.
    def full_mask(self, length, max_band=EXTENDED):
        count = sum(1 for b in self._bands.get(length, ()) if b <= max_band)
        return (1 << count) - 1

    def letter_masks(self, length, max_band=EXTENDED):
        """For each position, {letter: mask of the words with it there}."""
        if (length, max_band) not in self._masks:
            count = self.full_mask(length, max_band).bit_length()
            columns = []
            for position in range(length):
                flags = {}
                for n, word in enumerate(self._words.get(length, ())[:count]):
                    flags.setdefault(word[position],
                                     bytearray(count // 8 + 1))[n >> 3] |= 1 << (n & 7)
                columns.append({letter: int.from_bytes(bits, "little")
                                for letter, bits in flags.items()})
            self._masks[(length, max_band)] = columns
        return self._masks[(length, max_band)]

    def bit(self, word):
        length = len(word)
        if length not in self._place:
            self._place[length] = {w: n for n, w in
                                   enumerate(self._words.get(length, ()))}
        return 1 << self._place[length][word]

    def from_mask(self, length, mask):
        words, out = self._words[length], []
        while mask:
            low = mask & -mask
            out.append(words[low.bit_length() - 1])
            mask ^= low
        return out

    def band(self, word):
        return self._band_of.get(word.upper())

    def contains(self, word):
        return word.upper() in self._band_of

    def stats(self):
        return {
            "words": len(self._band_of),
            "by_band": {
                BAND_NAMES[b]: sum(1 for v in self._band_of.values() if v == b)
                for b in range(self.max_band + 1)
            },
        }

"""Blackjack advisor for the Majestic table. Reads the totals the game prints
("У вас [14] , У дилера [7]"), shows the best move, its odds and your results.
Sends input only in AUTO mode (the AUTO button on the overlay).
Run: advisor.bat   Self-check: python advisor.py --test
"""
import ctypes
import json
import os
import sys
import threading
import time
from functools import lru_cache

import cv2
import numpy as np

# Built as an exe: results are kept beside the exe, bundled files come from inside it.
HERE = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
BUNDLE = getattr(sys, "_MEIPASS", HERE)
DATA = os.path.join(BUNDLE, "advisor_data.npz")  # glyph templates + test strips
STATS = os.path.join(HERE, "stats.json")
LOG = os.path.join(HERE, "advisor.log")
FAILS = os.path.join(HERE, "unreadable")  # crops the reader could not make out
SETTINGS = os.path.join(HERE, "settings.json")  # where the HUD sits on this screen; delete to redo

# Screen areas in 1920x1080 pixels (left, top, right, bottom); adjust if the HUD moves.
TOTALS = (780, 780, 1140, 820)
KEYS = (1100, 1026, 1910, 1066)
SPLIT_X = 1560     # the hit key sits left of this only when a split button is added
CHIPS = (300, 1034, 720, 1070)
MATCH = 0.75      # minimum template similarity
INTERVAL_S = 0.05
OUTSIDE_S = 20    # a balance change this long at the bet screen is not a bet
# Table rules, checked against the recorded hands with audit.py (2026-12-18).
PEEK = True       # the dealer checks for blackjack before you act
DAS = True        # a split hand may be doubled

HIT, STAND, DOUBLE, SPLIT = "hit", "stand", "double", "split"
AUTO_KEYS = {HIT: 0x0D, STAND: 0x20, DOUBLE: 0x09, SPLIT: 0x46}   # Enter, Space, Tab, F
# Martingale in AUTO: bet BASE_BET, double after a loss, back to BASE_BET after a win.
# The bet screen's "РАЗМЕР СТАВКИ" value moves with the arrows: +10 up to 100, then bigger steps.
BET = (1820, 945, 1900, 980)
BASE_BET = 10
ENTER, LEFT, RIGHT = 0x0D, 0x25, 0x27


AUTOLOG = os.path.join(HERE, "auto.log")
_ELEVATED = None      # IsUserAnAdmin, resolved on the first send


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_ulonglong)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_ulonglong)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        # Windows' union is 32 bytes (MOUSEINPUT-sized). KEYBDINPUT alone would make it
        # 24, so cbSize would be 32 and SendInput would reject every event.
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]

    # Canonical x64 INPUT: type(4) + 4-byte pad + 32-byte union = 40 bytes, union at 8.
    _fields_ = [("type", ctypes.c_ulong), ("pad", ctypes.c_ubyte * 4), ("u", _U)]


def send_key(vk):
    """Sends a key to the game (auto mode). GTA must be the foreground window, which the
    worker already checks; the overlay is WS_EX_NOACTIVATE, so it never takes focus.
    SendInput (not keybd_event) with vk AND scan code: games reading raw input want the
    scan code. auto.log also carries the foreground pid and our elevation, so a silent
    UIPI block (GTA elevated, advisor not) is visible."""
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32
    shell32.IsUserAnAdmin.restype = ctypes.c_bool
    user32.SendInput.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_int]
    scan = user32.MapVirtualKeyW(vk, 0)
    sent = 0
    ext = 0x0001 if 0x21 <= vk <= 0x28 else 0          # arrows are extended keys, else they read as numpad
    for flags in (ext, ext | 0x0002):                  # key down, then up
        inp = _INPUT(type=1, u=_INPUT._U(ki=_KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags)))
        sent += user32.SendInput(1, ctypes.cast(ctypes.byref(inp), ctypes.c_void_p),
                                 ctypes.sizeof(inp))
    fg = user32.GetForegroundWindow()
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
    global _ELEVATED
    if _ELEVATED is None:
        _ELEVATED = bool(shell32.IsUserAnAdmin())
    with open(AUTOLOG, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} vk={vk:#04x} sent={sent}/2 "
                f"pid={pid.value} elevated={_ELEVATED}\n")

# ---------------------------------------------------------------- odds
# ponytail: infinite deck, count cards/decks only if the shoe size becomes known.
NORMAL_TENS = 4 / 13
PRIOR_CARDS = 300     # a normal deck is trusted as much as this many recorded cards
CARDS = [(c, NORMAL_TENS if c == 10 else 1 / 13) for c in range(2, 12)]


def use_tens(share):
    """Work out all odds for a deck with this share of ten-value cards."""
    CARDS[:] = [(c, share if c == 10 else (1 - share) / 9) for c in range(2, 12)]
    for f in (dealer_final, stand_odds, draw_odds, split_odds, split_ev):
        f.cache_clear()


def learned_tens(hands):
    """Share of tens at this table: recorded cards weighed against a normal deck."""
    cards = [c for h in hands if h["ok"] for c in h["player"] + h["dealer"]]
    return (PRIOR_CARDS * NORMAL_TENS + cards.count(10)) / (PRIOR_CARDS + len(cards))


def add(total, soft, card):
    total += card
    if card == 11:
        if soft or total > 21:
            total -= 10          # this ace counts as 1
        else:
            return total, True
    if total > 21 and soft:
        return total - 10, False
    return total, soft


@lru_cache(None)
def dealer_final(total, soft, first):
    """Distribution of the dealer's final total (22 = bust); stands on every 17."""
    if total >= 17:
        return {min(total, 22): 1.0}
    out, weight = {}, 0.0
    for c, p in CARDS:
        if first and PEEK and total + c == 21:
            continue             # blackjack already ruled out
        weight += p
        for k, q in dealer_final(*add(total, soft, c), False).items():
            out[k] = out.get(k, 0) + p * q
    return {k: v / weight for k, v in out.items()}


@lru_cache(None)
def stand_odds(total, dealer):
    if total > 21:
        return 0.0, 0.0, 1.0
    d = dealer_final(dealer, dealer == 11, True)
    win = sum(p for k, p in d.items() if k > 21 or k < total)
    push = d.get(total, 0.0)
    return win, push, 1 - win - push


def ev(odds):
    return odds[0] - odds[2]


@lru_cache(None)
def draw_odds(total, soft, dealer, last):
    """(win, push, lose) after one more card; last = no choice afterwards (double)."""
    out = [0.0, 0.0, 0.0]
    for c, p in CARDS:
        t, s = add(total, soft, c)
        odds = stand_odds(t, dealer)
        if not last and t < 21:
            odds = max(odds, draw_odds(t, s, dealer, False), key=ev)
        for i in range(3):
            out[i] += p * odds[i]
    return tuple(out)


@lru_cache(None)
def split_odds(card, dealer):
    """Odds of each of the two hands after a split, if neither is doubled (shown on screen).
    ponytail: no re-split and split aces get one card; adjust if seen."""
    out = [0.0, 0.0, 0.0]
    for c, p in CARDS:
        t, s = add(*add(0, False, card), c)
        odds = stand_odds(t, dealer)
        if card != 11 and t < 21:
            odds = max(odds, draw_odds(t, s, dealer, False), key=ev)
        for i in range(3):
            out[i] += p * odds[i]
    return tuple(out)


@lru_cache(None)
def split_ev(card, dealer):
    """Chips won per split hand, in bets; the table allows a double after a split."""
    total = 0.0
    for c, p in CARDS:
        t, s = add(*add(0, False, card), c)
        best = ev(stand_odds(t, dealer))
        if card != 11 and t < 21:
            best = max(best, ev(draw_odds(t, s, dealer, False)),
                       2 * ev(draw_odds(t, s, dealer, True)) if DAS else -2)
        total += p * best
    return total


def moves(total, soft, dealer, can_double, can_split=False):
    """[(move, (win, push, lose))], best expected money first."""
    opts = [(STAND, stand_odds(total, dealer))]
    if total < 21:
        opts.append((HIT, draw_odds(total, soft, dealer, False)))
        if can_double:
            opts.append((DOUBLE, draw_odds(total, soft, dealer, True)))
    if can_split and total % 2 == 0:
        card = 11 if soft and total == 12 else total // 2
        opts.append((SPLIT, split_odds(card, dealer)))
    value = lambda m, o: 2 * split_ev(card, dealer) if m == SPLIT else (2 if m == DOUBLE else 1) * ev(o)
    opts.sort(key=lambda o: -value(*o))
    return opts


# ---------------------------------------------------------------- reading
def grey(img):
    """White HUD text stays, coloured background drops out."""
    return np.clip(img[:, :, :3].min(2).astype(np.int16) * 2 - 230, 0, 255).astype(np.uint8)


def totals_grey(img):
    """Keeps only the neutral grey of the totals text. The cream table print, skin and wood
    are warmer, and white cards are brighter, so they drop out in every camera view."""
    i = img[:, :, :3].astype(np.int16)
    warm = np.abs(i[:, :, 2] - i[:, :, 0])
    keep = np.clip((15 - warm) / 8, 0, 1) * np.clip((226 - i.max(2)) / 12, 0, 1)
    return (grey(img) * keep).astype(np.uint8)


def find(strip, tpl, x0=0, x1=None):
    part = strip[:, x0:x1]
    if part.shape[1] < tpl.shape[1]:
        return 0.0, 0
    _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(part, tpl, cv2.TM_CCOEFF_NORMED))
    return score, x0 + loc[0]


def load_templates():
    with np.load(DATA) as z:
        return {k[2:]: z[k] for k in z.files if k.startswith("t_")}


def read_number(strip, tpl, x):
    """Digits from x up to the closing bracket; None if anything is unclear."""
    text = ""
    for _ in range(3):
        best = max((find(strip, tpl[g], max(0, x - 3), x + tpl[g].shape[1] + 4) + (g,)
                    for g in "0123456789]"), key=lambda b: b[0])
        if best[0] < MATCH:
            return None
        if best[2] == "]":
            return int(text) if text else None
        text += best[2]
        x = best[1] + tpl[best[2]].shape[1] - 2   # templates carry 1 px padding per side
    return None


def find_dealer(strip, tpl):
    """(score, x where the dealer's number starts). Chips can cover most of the word, so its
    last letters and the bracket are enough."""
    word = tpl["dealer"]
    whole, x = find(strip, word)
    if whole >= MATCH:
        return whole, x + word.shape[1] - 2
    tail = word[:, -36:]
    score, x = find(strip, tail, find(strip, tpl["you"])[1] + tpl["you"].shape[1] + 20)
    return score, x + tail.shape[1] - 2


def read_parts(strip, tpl):
    """(text seen, your total, second hand, dealer total); None where unreadable."""
    sp, xp = find(strip, tpl["you"])
    sd, xd = find_dealer(strip, tpl)
    p = read_number(strip, tpl, xp + tpl["you"].shape[1] - 2) if sp >= MATCH else None
    d = read_number(strip, tpl, xd) if sd >= MATCH else None
    return sp >= MATCH or sd >= MATCH, p, read_second(strip, tpl) if sp >= MATCH else None, d


def read_second(strip, tpl):
    """Total of the second hand after a split ("... и [13]"), None without one, "?" if unclear."""
    score, x = find(strip[:, :find_dealer(strip, tpl)[1] - 60], tpl["and"])
    if score < MATCH:
        return None
    n = read_number(strip, tpl, x + tpl["and"].shape[1] - 2)
    return "?" if n is None else n


def read_table(area, tpl):
    """(totals, second hand). Plain grey reads best over a hand, the colour filter over the
    table print, so try both and distrust them when they disagree."""
    parts = [read_parts(strip, tpl) for strip in (totals_grey(area), grey(area))]
    if not any(part[0] for part in parts):
        return None, None
    values = []
    for i in (1, 2, 3):
        read = {part[i] for part in parts if part[i] is not None}
        if len(read) > 1:
            read.discard("?")        # one filter lost it, the other may have it
        if i == 2 and len(read) > 1:
            read = {"?"}
        # The second hand's total is printed over its cards and is often unreadable ("?");
        # that must not hide the first hand and the dealer.
        if len(read) > 1 or (i != 2 and ("?" in read or not read)):
            return "?", None
        values.append(read.pop() if read else None)
    return (values[0], values[2]), values[1]


def read_keys(strip, tpl):
    """(hit key shown, double offered, split offered)"""
    score, x = find(strip, tpl["enter"])
    enter, tab = score >= MATCH, find(strip, tpl["tab"])[0] >= MATCH
    return enter, tab, enter and tab and KEYS[0] + x < SPLIT_X


def read_bet(img, tpl):
    """The bet size on the bet screen ("РАЗМЕР СТАВКИ 150"), or None. A digit without a
    template (4 was never seen on screen) makes it None, never a wrong number."""
    g = np.clip((img[:, :, :3].min(2).astype(np.int16) - 120) * 2, 0, 255).astype(np.uint8)
    cols = np.flatnonzero((g > 100).sum(0))
    if not len(cols) or len(cols) > 40:
        return None
    runs, start = [], cols[0]
    for a, b in zip(cols, cols[1:]):
        if b - a > 1:
            runs.append((start, a))
            start = b
    runs.append((start, cols[-1]))
    text = ""
    for a, b in runs:
        glyph = np.pad(g[:, max(0, a - 1):b + 2], ((0, 0), (3, 3)))   # no bits of the neighbours
        scores = sorted(((max(cv2.matchTemplate(glyph, t, cv2.TM_CCOEFF_NORMED).max()   # b0, b0a...: sub-pixel variants
                              for k, t in tpl.items() if k[:2] == "b" + d), d)
                         for d in "0123456789" if "b" + d in tpl), reverse=True)
        if scores[0][0] < 0.75 or scores[0][0] - scores[1][0] < 0.1:
            return None
        text += scores[0][1]
    return int(text) if text else None


BETS = list(range(10, 101, 10)) + list(range(150, 501, 50))   # the arrows step through these


def mart_bet(lost):
    """Martingale on this table's bet steps: the smallest bet that wins back `lost` chips plus
    BASE_BET (10, 20, 40, 80, then 200, 400...). None when that is over the 500 maximum."""
    return next((b for b in BETS if b >= lost + BASE_BET), None)


def bet_key(value, target):
    """Next key at the bet screen: ENTER once the bet shown is the target, else an arrow."""
    if value is None:
        return None                  # not read: wait for a clear reading
    return ENTER if value == target else RIGHT if value < target else LEFT


def read_chips(img, tpl):
    """Chip balance: the bold white number right of the orange chip icon, or None."""
    score, x = find(img[:, :, :3], tpl["chip"])
    if score < 0.8:
        return None
    strip = chip_grey(img[:, x + tpl["chip"].shape[1]:][:, :130])
    hits = []
    for g in "0123456789":
        scores = cv2.matchTemplate(strip, tpl["c" + g], cv2.TM_CCOEFF_NORMED).max(0)
        hits += [(scores[i], i, i + tpl["c" + g].shape[1], g) for i in np.flatnonzero(scores >= 0.8)]
    digits, left = [], strip.copy()
    for _, a, b, g in sorted(hits, reverse=True):     # best first, no overlaps (digits may touch)
        if all(b - 3 <= a2 or a >= b2 - 3 for a2, b2, _ in digits):
            digits.append((a, b, g))
            left[:, a:b] = 0
    # Anything bright left beside the digits, in their rows, was not recognised.
    if not digits or segments(left[11:25, :max(b for _, b, _ in digits) + 14]):
        return None
    return int("".join(g for _, _, g in sorted(digits)))


def chip_grey(img):
    return np.clip((img[:, :, :3].min(2).astype(np.int16) - 150) * 3, 0, 255).astype(np.uint8)


def segments(strip):
    """Column ranges that contain bright pixels."""
    edge = np.flatnonzero(np.diff(np.concatenate(([0], (strip > 128).any(0), [0])).astype(int)))
    return list(zip(edge[::2], edge[1::2]))


# ---------------------------------------------------------------- other screens
# Where each HUD part's landmark sits in the 1920x1080 layout the boxes above are measured in.
LANDMARKS = {"totals": (970, 785), "keys": (1898, 1034), "chips": (426, 1040)}


def best_at(img, t):
    _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(img, t, cv2.TM_CCOEFF_NORMED))
    return score, loc


def crop(img, box, dx, dy):
    l, t, r, b = box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy
    if l < 0 or t < 0 or r > img.shape[1] or b > img.shape[0]:
        return None
    return img[t:b, l:r]


def locate(frame, tpl, s):
    """HUD parts found in a full screenshot drawn s times the 1920x1080 size:
    {part: (s, dx, dy)}, the shift in 1920x1080 pixels. Only parts on screen and readable."""
    h, w = frame.shape[:2]
    img = frame if s == 1 else cv2.resize(frame, (round(w / s), round(h / s)), interpolation=cv2.INTER_AREA)
    found = {}

    def keep(part, x, y, box, ok):
        dx, dy = x - LANDMARKS[part][0], y - LANDMARKS[part][1]
        area = crop(img, box, dx, dy)
        if area is not None and ok(area):
            found[part] = (s, dx, dy)
    score, (x, y) = best_at(totals_grey(img), tpl["dealer"])
    if score >= MATCH:
        keep("totals", x, y, TOTALS, lambda a: read_table(a, tpl)[0] not in (None, "?"))
    g = grey(img)
    ends = [(x + tpl[k].shape[1], y) for k in ("enter", "tab")
            for score, (x, y) in [best_at(g, tpl[k])] if score >= 0.9]
    if ends:                         # the bar is right-aligned: its last key marks it
        keep("keys", *max(ends), KEYS, lambda a: any(read_keys(grey(a), tpl)[:2]))
    score, (x, y) = best_at(img, tpl["chip"])
    if score >= 0.8:
        keep("chips", x, y, CHIPS, lambda a: read_chips(a, tpl) is not None)
    return found


def calibrate(frame, tpl, cal):
    """Adds the parts found in this screenshot to cal; True if anything new was found."""
    h, w = frame.shape[:2]
    new = {}
    for s in sorted({round(h / 1080, 4), round(w / 1920, 4), 1.0}):
        for part, where in locate(frame, tpl, s).items():
            new.setdefault(part, where)
    added = {k: v for k, v in new.items() if k not in cal}
    cal.update(added)
    return bool(added)


def load_settings():
    return {k: tuple(v) for k, v in (read_json(SETTINGS) or {}).items() if k in LANDMARKS}


def read_json(path):
    """The saved data, or None if there is none. A file briefly locked (antivirus scanning it)
    is waited for, never taken as empty: that would overwrite it with nothing on the next save.
    A damaged file is kept as .broken."""
    for _ in range(40):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return None
        except PermissionError:
            time.sleep(0.05)
        except ValueError:
            os.replace(path, path + ".broken")
            return None
    raise PermissionError(f"{path} stays locked")


def write_json(path, data):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f)
    for _ in range(40):
        try:
            return os.replace(path + ".tmp", path)
        except PermissionError:
            time.sleep(0.05)
    os.replace(path + ".tmp", path)


# ---------------------------------------------------------------- following a hand
class Table:
    """Turns successive readings into: current hand, whether an ace counts 11, result."""

    def __init__(self):
        self.done = None         # totals of the hand just settled
        self.clear()

    def clear(self):
        self.p = self.d = 0
        self.soft = False        # None = unknown (advisor was started mid-hand)
        self.seen_turn = self.turn = self.can_double = False
        self.off = self.gone = 0
        self.offered = 0         # total when a split was offered
        self.split = False       # playing two hands
        self.p2, self.soft2 = None, False
        self.two = False         # the second hand's total has been on screen

    def feed(self, totals, turn, can_double, can_split=False, second=None):
        """Returns "win" / "lose" / "push" / "?" once when a hand ends, else None."""
        if totals == "?":
            return None
        if totals == (0, 0):
            self.done = None         # a new deal: the settled totals may come up again
        if totals is None or totals == (0, 0):
            self.turn = False
            self.gone += 1
            if self.gone < 3 or not self.p:
                return None
            result, done = self.result(), (self.p, self.d)
            self.clear()
            self.done = done
            return result
        if not self.p and totals == self.done:
            return None              # the settled hand flashing back up (seen 17:30): don't count it twice
        self.gone = 0
        p, d = totals
        if turn and can_split:
            self.offered = p
        elif self.offered and not self.split:
            # A drawn card takes the double button away; after a split it is still there.
            self.split = p < self.offered and not self.soft or (turn and can_double and self.off >= 3)
        if second is not None:
            card = self.offered // 2 if self.offered and not (self.offered == 12 and self.soft) else 11
            if not self.two:         # first look at the two hands
                self.two = self.split = True
                self.soft = card == 11 or p - card == 11 if self.offered else None
                self.p = p
            if second == "?":
                pass                 # printed over its cards and unreadable: keep the last total
            elif self.p2 is None:
                self.soft2 = card == 11 or second - card == 11 if self.offered else None
                self.p2 = second
            elif second != self.p2:
                step = second - self.p2
                self.soft2 = step == 11 or (self.soft2 and step > 0)
                self.p2 = second
        if p != self.p:
            self.soft = None if self.split and not self.two else self.next_soft(p, d)
            self.seen_turn = False
        elif turn and self.seen_turn and self.off >= 3 and self.soft and not self.split:
            self.soft = False    # drew a card, total unchanged: the ace dropped to 1
        self.off = 0 if turn else self.off + 1
        self.seen_turn |= turn
        if turn and p < 12:
            self.soft = False
        self.p, self.d, self.turn, self.can_double = p, d, turn, can_double
        return None

    def next_soft(self, p, d):
        if self.p == 0:                      # first reading of this hand
            if d == 0:
                return p in (1, 11)          # exactly one card so far
            return False if p < 11 else None
        step = p - self.p
        if self.soft is None or step > 11:
            return None
        if step == 11:
            return True
        return self.soft and step > 0

    def result(self):
        p, d = self.p, self.d
        if self.split:
            if self.p2 is None:
                return "?"
            return "+".join(self.settle(t, d) for t in (p, self.p2))
        return self.settle(p, d)

    @staticmethod
    def settle(p, d):
        if p > 21:
            return "lose"
        if d > 21:
            return "win"
        if d >= 17:
            return "win" if p > d else "lose" if p < d else "push"
        return "win" if p == 21 else "?"     # ended before the dealer finished


# ---------------------------------------------------------------- results
class Stats:
    """Wins, losses and chips since the last reset; survives restarts."""
    COUNTS = ("win", "push", "lose", "?")

    def __init__(self, path=STATS):
        self.path = path
        self.reset(save=False)
        old = read_json(path)
        if old:
            for k in self.COUNTS:
                self.n[k] = int(old.get(k, 0))
            self.start, self.chips = old.get("start"), old.get("chips")
            self.history = list(old.get("history", []))

    def reset(self, save=True):
        self.n = dict.fromkeys(self.COUNTS, 0)
        self.start = self.chips = None
        self.history = []
        self.played = False      # a hand was played since the last balance reading
        self.delta = None        # chips won or lost in the last hand
        self.pending = None      # (balance, since): changed, but no hand played yet
        if save:
            self.save()

    def save(self):
        write_json(self.path, {**self.n, "start": self.start, "chips": self.chips,
                               "history": self.history[-500:]})

    def hand(self, result):
        self.n[result] += 1
        self.played, self.delta, self.pending = True, None, None
        self.save()

    def balance(self, chips, now=None):
        """Call with the balance shown at the bet screen, where finished hands are settled."""
        now = time.time() if now is None else now
        if self.start is None:
            self.start, self.history = chips, [chips]
        elif self.played:
            self.delta = chips - self.chips
            self.history.append(chips)
        elif chips == self.chips:
            self.pending = None
            return
        elif not self.pending or self.pending[0] != chips:
            self.pending = (chips, now)      # most likely the next bet leaving the balance
            return
        elif now - self.pending[1] < OUTSIDE_S:
            return
        else:                    # stayed changed without a hand: bought or cashed out chips
            shift = chips - self.chips
            self.start += shift
            self.history = [v + shift for v in self.history]
        self.chips, self.played, self.pending = chips, False, None
        self.save()


# ---------------------------------------------------------------- window
def main():
    import tkinter as tk
    import mss
    from PIL import ImageTk
    import overlay
    from snap import foreground_exe

    ctypes.windll.user32.SetProcessDPIAware()
    tpl, stats, lock = load_templates(), Stats(), threading.Lock()
    try:
        from report import parse
        with open(LOG, encoding="utf-8") as f:
            use_tens(learned_tens(parse(f)))
    except OSError:
        pass                       # nothing recorded yet: normal deck
    shared = {"hand": None, "title": "Waiting for a hand", "last": None, "live": None, "split": None, "auto": False, "mart": True}

    def worker():
        grabber = mss.mss()
        mon = grabber.monitors[1]
        sx, sy = mon["width"] / 1920, mon["height"] / 1080

        cal, searched = load_settings(), 0.0

        def grab(box, part=None):
            """box in 1920x1080 pixels; moved and scaled to where calibration found that part."""
            l, t, r, b = box
            if part in cal:
                s, dx, dy = cal[part]
                l, t, r, b, kx, ky = l + dx, t + dy, r + dx, b + dy, s, s
            else:            # not found yet: assume the 1920x1080 layout stretched to the screen
                kx, ky = sx, sy
            img = np.array(grabber.grab({
                "left": mon["left"] + round(l * kx), "top": mon["top"] + round(t * ky),
                "width": round((r - l) * kx), "height": round((b - t) * ky)}))[:, :, :3].copy()
            if (kx, ky) != (1, 1):
                img = cv2.resize(img, (r - l, b - t), interpolation=cv2.INTER_AREA)
            return img

        table, prev, logged, money, unread, shot_at = Table(), None, None, None, 0, 0.0
        mg = {"top": None, "enter": 0.0}    # Martingale: balance before this losing streak; last ENTER
        sent = [None, 0.0]                 # (reading acted on, when): one press per change, re-press if it lingers
        os.makedirs(FAILS, exist_ok=True)
        while True:
            time.sleep(INTERVAL_S)
            try:
                if foreground_exe() != "gta5.exe":
                    shared.update(hand=None, title="Switch to GTA")
                    prev = None
                    continue
                if len(cal) < len(LANDMARKS) and time.time() - searched > 2:
                    searched = time.time()       # look for the parts not found yet on this screen
                    if calibrate(np.array(grabber.grab(mon))[:, :, :3].copy(), tpl, cal):
                        write_json(SETTINGS, cal)
                t0 = time.perf_counter()
                totals, second = read_table(area := grab(TOTALS, "totals"), tpl)
                enter, tab, split = read_keys(grey(bar := grab(KEYS, "keys")), tpl)
                betting = totals is None and enter
                seen, money = money, read_chips(grab(CHIPS, "chips"), tpl)
                if money is not None and money == seen:
                    shared["live"] = money
                chips = money if betting else None
                bet = read_bet(grab(BET, "keys"), tpl) if betting else None
                now = (totals, enter, tab, chips, split, second, bet)
                ms = (time.perf_counter() - t0) * 1000
                unread = unread + 1 if totals == "?" else 0
                if unread >= 5:    # say so instead of leaving old advice up
                    shared.update(hand=None, title="Can't read the totals")
                    if unread == 5 and len(os.listdir(FAILS)) < 100:
                        cv2.imwrite(os.path.join(FAILS, time.strftime("%Y%m%d_%H%M%S.png")), area)
                    prev = now
                    continue
                same, prev = now == prev, now
                if not same:       # trust a reading only when seen twice in a row
                    continue
                with lock:
                    result = table.feed(totals, enter and not betting, tab, split, second)
                    if result:
                        parts = result.split("+")
                        for part in parts:
                            stats.hand(part)
                        shared["last"] = parts[0] if len(set(parts)) == 1 else "split"
                    if totals is not None:
                        stats.pending = None     # cards are out, so it was a bet
                    if chips is not None and not table.p:
                        stats.balance(chips)
                if table.offered and time.time() - shot_at > 1.5 and len(os.listdir(FAILS)) < 100:
                    shot_at = time.time()          # full frames, to learn how two hands are shown
                    cv2.imwrite(os.path.join(FAILS, time.strftime("two_hands_%H%M%S.jpg")),
                                grab((0, 0, 1920, 1080)))
                if table.turn and 4 <= table.p <= 21 and 2 <= table.d <= 11:
                    p, d, soft, dbl = table.p, table.d, table.soft, table.can_double
                    # AUTO never splits: after a split the game plays the hidden-total hand first,
                    # so AUTO can't play it. Skipping splits costs ~0.5% of a bet per hand.
                    options = moves(p, bool(soft), d, dbl, split and not shared["auto"])
                    if split and len(os.listdir(FAILS)) < 100:     # keep a few to learn the key
                        name = os.path.join(FAILS, f"split_{time.strftime('%H%M')}.png")
                        if not os.path.exists(name):
                            cv2.imwrite(name, bar)
                    alt = moves(p, True, d, dbl, split)[0][0] if soft is None and p >= 12 else None
                    shared["split"] = None if not table.split else [
                        (t, moves(t, bool(s), d, dbl)[0] if t and t < 22 else None)
                        for t, s in ((p, soft), (table.p2, table.soft2))]
                    shared["hand"] = (p, d, soft, options, alt if alt != options[0][0] else None)
                    # Two hands: the keys act on whichever hand the game is on (seen: the second
                    # one first), and its total may be hidden, so AUTO leaves split hands to you.
                    if shared["auto"] and not table.split and time.time() - sent[1] > (2.5 if now == sent[0] else 0.4):
                        sent[:] = now, time.time()
                        send_key(AUTO_KEYS[options[0][0]])
                else:
                    # MART off: flat BASE_BET bets (still set by the arrows, so a raised bet comes back down)
                    if betting and money is not None and (mg["top"] is None or money >= mg["top"]):
                        mg["top"] = money              # streak over (or first look): count losses from here
                    lost = mg["top"] - money if betting and money is not None and mg["top"] else 0
                    target = mart_bet(lost) if shared["mart"] else BASE_BET
                    shared.update(hand=None, title=(f"{'Martingale' if shared['mart'] else 'Flat'}: bet {target or 'over 500'}" if shared["auto"] else
                                                    "Place your bet") if betting else
                                  f"{table.p} vs {table.d or '?'}" if table.p else "Waiting for a hand")
                    if betting and shared["auto"] and time.time() - mg["enter"] > 4 and \
                            time.time() - sent[1] > (3 if now == sent[0] else 0.6):
                        stop = (f"Martingale stopped: need >500" if target is None else
                                f"Martingale stopped: {target} > chips" if money is not None and target > money else None)
                        key = None if stop else bet_key(bet, target)
                        if stop:
                            shared.update(auto=False, title=stop[:34])
                            mg["top"] = None
                        elif key:
                            sent[:] = now, time.time()
                            if key == ENTER:
                                mg["enter"] = time.time()  # the balance drops by the bet: don't re-bet on it
                            send_key(key)                 # arrows set the bet, Enter places it
                if now != logged or result:
                    logged = now
                    with open(LOG, "a", encoding="utf-8") as f:
                        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {now[:4]} soft={table.soft} "
                                f"{ms:.0f}ms {result or ''}\n")
            except Exception as e:  # keep running, but never leave stale advice up
                shared.update(hand=None, title=f"Error: {e}"[:34])

    root = tk.Tk()
    root.title("Blackjack Advisor")
    root.overrideredirect(True)
    root.attributes("-topmost", True, "-alpha", 0.94)
    root.geometry(f"{overlay.W}x{overlay.H}+24+24")
    pic = tk.Label(root, bd=0, bg=overlay.BODY)
    pic.pack()
    root.update_idletasks()
    user32 = ctypes.windll.user32
    hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
    # Clicking the overlay must not take the keyboard away from the game (WS_EX_NOACTIVATE).
    user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | 0x08000000)
    start, confirm_until = [0, 0], [0.0]

    def inside(e, area):
        return area[0] <= e.x <= area[2] and area[1] <= e.y <= area[3]

    def open_stats():
        try:
            import webbrowser
            import report
            webbrowser.open("file:///" + report.build().replace(os.sep, "/"))
        except Exception as e:
            shared.update(hand=None, title=f"Error: {e}"[:34])

    def press(e):
        start[:] = e.x, e.y
        if inside(e, overlay.CLOSE):
            root.destroy()
        elif inside(e, overlay.STATS):
            threading.Thread(target=open_stats, daemon=True).start()
        elif inside(e, overlay.RESET):
            if time.time() < confirm_until[0]:
                confirm_until[0] = 0.0
                with lock:
                    stats.reset()
                    shared["last"] = None
            else:
                confirm_until[0] = time.time() + 3
        elif inside(e, overlay.AUTO):
            shared["auto"] = not shared["auto"]
        elif inside(e, overlay.MART):
            shared["mart"] = not shared["mart"]

    pic.bind("<Button-1>", press)
    pic.bind("<B1-Motion>", lambda e: root.geometry(
        f"+{root.winfo_x() + e.x - start[0]}+{root.winfo_y() + e.y - start[1]}"))
    shown = [None]

    def refresh():
        with lock:
            last = shared["last"]
            note = {"win": "Last hand: won", "lose": "Last hand: lost",
                    "push": "Last hand: push", "?": "Last hand: not read", "split": "Last hands: one each way"}.get(last, "")
            if note and stats.delta is not None:
                note += f"  {overlay.signed(stats.delta)} chips"
            state = dict(hand=shared["hand"], split=shared["split"], title=shared["title"], note=note, note_kind=last,
                         win=stats.n["win"], push=stats.n["push"], lose=stats.n["lose"],
                         missed=stats.n["?"], start=stats.start, chips=stats.chips, live=shared["live"],
                         history=list(stats.history), confirm=time.time() < confirm_until[0], auto=shared["auto"], mart=shared["mart"])
        if state != shown[0]:
            shown[0] = state
            pic.image = ImageTk.PhotoImage(overlay.render(state))
            pic.config(image=pic.image)
        root.after(30, refresh)

    threading.Thread(target=worker, daemon=True).start()
    refresh()
    root.mainloop()


# ---------------------------------------------------------------- self-check
def test():
    best = lambda *a: moves(*a)[0][0]
    assert best(16, False, 10, False) == HIT and best(12, False, 4, True) == STAND
    assert best(11, False, 10, True) == DOUBLE and best(11, False, 10, False) == HIT
    assert best(18, True, 9, True) == HIT and best(18, True, 7, False) == STAND
    assert best(20, False, 6, True) == STAND and best(13, False, 9, True) == HIT
    for p in range(4, 22):
        for d in range(2, 12):
            for _, o in moves(p, False, d, True):
                assert abs(sum(o) - 1) < 1e-9 and min(o) > -1e-9
    assert abs(dealer_final(6, False, True)[22] - 0.4232) < 0.001   # published bust rate

    top = lambda p, d, soft=False: moves(p, soft, d, True, True)[0][0]
    assert top(16, 2) == SPLIT and top(12, 6, True) == SPLIT and top(20, 6) == STAND
    assert top(10, 5) == DOUBLE and top(8, 10) == HIT
    global DAS
    assert top(8, 5) == SPLIT and top(12, 2) == SPLIT        # 4,4 vs 5 and 6,6 vs 2 only with DAS
    DAS = False
    split_ev.cache_clear()
    assert top(8, 5) != SPLIT and top(12, 2) != SPLIT
    DAS = True
    split_ev.cache_clear()
    bar = np.zeros((40, KEYS[2] - KEYS[0]), np.uint8)
    marks = load_templates()
    for name, x in (("enter", 1400), ("tab", 1869)):
        t = marks[name]
        bar[8:8 + t.shape[0], x - KEYS[0]:x - KEYS[0] + t.shape[1]] = t
    assert read_keys(bar, marks) == (True, True, True)
    use_tens(0.25)                 # fewer tens: drawing is safer, standing weaker
    assert best(13, False, 4, True) == HIT and best(17, False, 10, False) == STAND
    assert abs(sum(p for _, p in CARDS) - 1) < 1e-9
    use_tens(NORMAL_TENS)
    assert best(13, False, 4, True) == STAND
    cards = {"ok": True, "player": [10] * 50 + [5] * 150, "dealer": []}
    assert 0.25 < learned_tens([cards]) < NORMAL_TENS and learned_tens([]) == NORMAL_TENS

    def play(*steps):
        t, out = Table(), None
        for totals, turn, dbl in steps:
            for _ in range(4):
                out = t.feed(totals, turn, dbl) or out
        return t, out
    end = (None, False, False)
    assert play(((10, 0), 0, 0), ((20, 6), 1, 1))[0].soft is False
    assert play(((11, 0), 0, 0), ((18, 6), 1, 1))[0].soft is True
    assert play(((6, 0), 0, 0), ((17, 6), 1, 1))[0].soft is True
    assert play(((6, 0), 0, 0), ((17, 6), 1, 1), ((13, 6), 1, 0))[0].soft is False
    assert play(((6, 0), 0, 0), ((17, 6), 1, 1), ((17, 6), 0, 0), ((17, 6), 1, 0))[0].soft is False
    assert play(((15, 9), 1, 0))[0].soft is None
    def pair(*steps):
        t = Table()
        for step in steps:
            for _ in range(4):
                t.feed(*step)
        return t
    deal = ((8, 0), 0, 0), ((8, 9), 0, 0), ((16, 9), 1, 1, 1), ((16, 9), 0, 0)
    assert pair(*deal, ((10, 9), 0, 0), ((10, 9), 1, 1)).split          # as seen in the game
    assert pair(*deal, ((18, 9), 0, 0), ((18, 9), 1, 1)).split
    two = pair(((6, 0), 0, 0), ((6, 6), 0, 0), ((12, 6), 1, 1, 1), ((12, 6), 0, 0),
               ((17, 6), 0, 0, 0, 6), ((17, 6), 1, 1, 0, 13))               # as seen in the game
    assert (two.split, two.soft, two.p2, two.soft2) == (True, True, 13, False)
    two.d = 18
    assert two.result() == "lose+lose"
    assert not pair(*deal, ((18, 9), 0, 0), ((18, 9), 1, 0)).split      # an ordinary hit
    hid = pair(*deal, ((13, 9), 0, 0, 0, "?"), ((13, 9), 1, 1, 0, "?"))  # 8,8 split, 2nd total under a card
    assert (hid.split, hid.soft, hid.p2) == (True, False, None)
    hid.feed((23, 9), 0, 0, False, 20)
    hid.d = 19
    assert (hid.p2, hid.result()) == (20, "lose+win")
    _, out = play(((22, 19), 0, 0), end, end, ((22, 19), 0, 0), end, end)   # flash-back after settling
    assert out == "lose"
    t = Table()
    results = [t.feed(*s) for s in [((22, 19), 0, 0)] * 2 + [end] * 4 + [((22, 19), 0, 0)] * 2 + [end] * 4]
    assert [r for r in results if r] == ["lose"]
    for last, want in (((17, 18), "lose"), ((19, 17), "win"), ((18, 18), "push"),
                       ((25, 9), "lose"), ((15, 24), "win"), ((15, 9), "?")):
        assert play((last, 0, 0), end, end)[1] == want, last

    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        st = Stats(os.path.join(tmp, "s.json"))
        st.balance(1000)
        st.hand("win"), st.balance(1010)
        assert (st.start, st.chips, st.delta) == (1000, 1010, 10)
        st.balance(910, 0), st.balance(910, 5)               # a bet, not a loss yet
        assert (st.start, st.chips) == (1000, 1010)
        st.hand("win"), st.balance(1110)
        assert st.delta == 100
        st.hand("lose"), st.balance(1010)
        st.balance(1510, 100), st.balance(1510, 130)         # bought 500 chips
        assert st.chips - st.start == 10
        st.hand("lose"), st.balance(1490)
        again = Stats(st.path)
        assert again.chips - again.start == -10 and again.n["win"] == 2, (again.start, again.chips)
        # A file locked for a moment (antivirus) is waited for, not read as empty.
        import msvcrt
        with open(st.path, "r+b") as f:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            threading.Timer(0.3, lambda: msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)).start()
            time.sleep(0.05)
            locked = Stats(st.path)
        assert locked.n["win"] == 2, locked.n
        with open(st.path, "w") as f:
            f.write("{broken")
        assert Stats(st.path).n["win"] == 0 and os.path.exists(st.path + ".broken")

    tpl, n, ms = load_templates(), 0, []
    with np.load(DATA) as z:
        for strip, keys, want in zip(z["x_totals"], z["x_keys"], z["x_want"]):
            t0 = time.perf_counter()
            got = read_table(strip, tpl)[0]
            k = read_keys(keys, tpl)
            assert not k[2]
            k = k[:2]
            ms.append((time.perf_counter() - t0) * 1000)
            want = tuple(int(v) for v in want)
            assert (got or (-1, -1)) + tuple(map(int, k)) == want, (n, got, k, want)
            n += 1
        for img, want in zip(z["x_chips"], z["x_balance"]):
            assert read_chips(img, tpl) == want, (read_chips(img, tpl), want)
        for img, want in zip(z["x_split"], z["x_pairs"]):
            assert read_table(img, tpl) == ((want[0], want[2]), want[1]), (read_table(img, tpl), want)
        frame = cv2.imdecode(z["x_frame"], cv2.IMREAD_COLOR)        # a real 1920x1080 screenshot
    for size, place, want in (((1920, 1080), None, (1, 0, 0)), ((2560, 1440), None, (2560 / 1920, 0, 0)),
                              ((2560, 1080), (320, 0), (1, 320, 0)), ((1920, 1200), (0, 60), (1, 0, 60))):
        img = cv2.resize(frame, size) if place is None else np.zeros((size[1], size[0], 3), np.uint8)
        if place:                                                      # ultrawide / 16:10 with black bars
            img[place[1]:place[1] + 1080, place[0]:place[0] + 1920] = frame
        cal = {}
        assert calibrate(img, tpl, cal) and set(cal) == set(LANDMARKS), (size, cal)
        for part, (s, dx, dy) in cal.items():
            assert abs(s - want[0]) < 1e-3 and abs(dx - want[1]) <= 3 and dy == want[2], (size, part, cal)
    print(f"OK: {n} real screens read correctly, {sum(ms) / n:.1f} ms average")
    assert set(AUTO_KEYS) == {HIT, STAND, DOUBLE, SPLIT}   # auto mode covers every move
    with np.load(DATA) as z:                               # bet screen values, read from real screens
        assert [read_bet(s, tpl) for s in z["x_bets"]] == list(z["x_bet_values"])
    assert bet_key(10, 10) == ENTER and bet_key(80, 10) == LEFT and bet_key(None, 10) is None
    assert bet_key(30, 40) == RIGHT and bet_key(50, 40) == LEFT and bet_key(200, 200) == ENTER
    # losses in a row 10, 20, 40, 80 -> next bets 20, 40, 80, then 200 (160 isn't a step), 400, over max
    assert [mart_bet(x) for x in (0, 10, 30, 70, 150, 350, 750)] == [10, 20, 40, 80, 200, 400, None]
    assert mart_bet(20) == 30                               # a lost double counts its 2x


if __name__ == "__main__":
    test() if "--test" in sys.argv else main()

"""Statistics page for the blackjack advisor: rebuilds every hand, card by card, from
advisor.log and writes report.html (with an offline session simulator).
Run: python report.py   Self-check: python report.py --test
"""
import json
import os
import re
import sys
import time
from math import erfc, sqrt

import advisor as A

OUT = os.path.join(A.HERE, "report.html")
LINE = re.compile(r"(?:(\d{4}-\d\d-\d\d) )?(\d\d:\d\d:\d\d) \((None|\((\d+), (\d+)\)|'\?'), (\w+), (\w+)"
                  r"(?:, (\w+))?\) soft=(\w+) \d+ms ?(\S*)")


class Side:
    """Recovers the cards of one side from its running total (10 = ten or face, 11 = ace)."""

    def __init__(self):
        self.total, self.soft, self.cards, self.ok = 0, False, [], True

    def see(self, total):
        step = total - self.total
        if step == 0:
            return False
        if self.total == 0:
            card, self.soft = total, total == 11
        elif step == 11 and not self.soft:
            card, self.soft = 11, True
        elif step == 1:
            card = 11
        elif 2 <= step <= 10:
            card = step
        elif self.soft and -9 <= step < 0:
            card, self.soft = step + 10, False
            card = 11 if card == 1 else card
        else:
            card = None
        self.ok &= card is not None and 2 <= card <= 11
        self.cards.append(card)
        self.total = total
        return True


def parse(lines):
    """-> list of hands: time, cards, totals, result, chips won, decisions."""
    hands, cur, chips, waiting = [], None, None, None
    pending = None               # (balance, clock) changed at the bet screen without a hand
    for line in lines:
        m = LINE.match(line)
        if not m:
            continue
        date, clock, what, p, d, enter, tab, money, soft, result = m.groups()
        enter, tab = enter == "True", tab == "True"
        h, mi, s = map(int, clock.split(":"))
        at = h * 3600 + mi * 60 + s
        if pending and (at - pending[1]) % 86400 >= A.OUTSIDE_S:
            chips = pending[0]   # it stayed, so chips were bought or cashed out
        pending = None
        if money and money.isdigit():
            money = int(money)
            if waiting is not None:
                waiting["delta"] = money - chips if chips is not None else None
                waiting["chips"], waiting = money, None
                chips_now = money
            elif result or chips is None:
                chips_now = money
            elif not cur and money != chips:
                pending, chips_now = (money, at), chips
            else:
                chips_now = chips
        else:
            money, chips_now = None, chips
        if p is not None and (int(p), int(d)) != (0, 0):
            if cur is None:
                cur = dict(time=f"{date or ''} {clock}".strip(), p=Side(), d=Side(),
                           turns=[], open=None)
            p, d = int(p), int(d)
            drew = cur["p"].see(p)
            if not drew and cur["p"].soft and soft == "False" and enter and len(cur["p"].cards) > 1:
                cur["p"].cards.append(10)            # soft total + ten leaves the total unchanged
                cur["p"].soft, drew = False, True
            if drew and cur["open"]:
                cur["turns"].append({**cur["open"], "did": "card"})
                cur["open"] = None
            if cur["d"].see(d) and cur["open"]:
                cur["turns"].append({**cur["open"], "did": "stand"})
                cur["open"] = None
            if enter and 4 <= p <= 21 and 2 <= d <= 11:
                if cur["turns"] and cur["turns"][-1]["did"] == "card":
                    cur["turns"][-1]["did"] = "hit"
                cur["open"] = dict(p=p, d=d, soft=None if soft == "None" else cur["p"].soft and p >= 12,  # no soft 11 at a decision
                                   double=tab)
        if result and cur:
            for t in cur["turns"]:
                if t["did"] == "card":               # one card, then no further turn
                    t["did"] = "double" if t["double"] and cur["p"].total <= 21 else "hit"
            hand = dict(time=cur["time"], player=cur["p"].cards, dealer=cur["d"].cards,
                        total=cur["p"].total, dealer_total=cur["d"].total, result=result,
                        turns=cur["turns"], ok=cur["p"].ok and cur["d"].ok, delta=None)
            hands.append(hand)
            cur = None
            if money is not None:
                hand["delta"] = money - chips if chips is not None else None
                hand["chips"] = money
            else:
                waiting = hand
        chips = chips_now
    return hands


def perfect():
    """Exact chances of one hand with perfect play: {result in bets: probability}."""
    chance, out = dict(A.CARDS), {}

    def put(value, p):
        out[value] = out.get(value, 0) + p
    for a, pa in A.CARDS:
        for b, pb in A.CARDS:
            for d, pd in A.CARDS:
                pr = pa * pb * pd
                dealer_bj = chance[10] if d == 11 else chance[11] if d == 10 else 0
                t, s = A.add(*A.add(0, False, a), b)
                if t == 21:
                    put(0, pr * dealer_bj), put(1.5, pr * (1 - dealer_bj))
                    continue
                move, odds = A.moves(t, s, d, True)[0]
                k = 2 if move == A.DOUBLE else 1
                put(-1, pr * dealer_bj)
                for value, o in zip((k, 0, -k), odds):
                    put(value, pr * (1 - dealer_bj) * o)
    return out


def summary(hands):
    n = {k: sum(h["result"] == k for h in hands) for k in ("win", "push", "lose")}
    total = sum(n.values())
    dist = perfect()
    exp = {"win": sum(p for v, p in dist.items() if v > 0), "push": dist[0],
           "lose": sum(p for v, p in dist.items() if v < 0)}
    followed = decided = 0
    best = lambda t: A.moves(t["p"], bool(t["soft"]), t["d"], t["double"])[0][0]
    share = dict(A.CARDS)[10]                        # advice changed once the deck was learned,
    A.use_tens(A.NORMAL_TENS)                        # so either version counts as followed
    normal = {id(t): best(t) for h in hands for t in h["turns"]}
    A.use_tens(share)
    for h in hands:
        for t in h["turns"]:
            if t["soft"] is None or t["did"] not in ("hit", "stand", "double"):
                continue
            decided += 1
            followed += t["did"] in (best(t), normal[id(t)])
    luck = None
    if total:                                        # how often luck alone is this bad or worse
        z = (n["win"] - total * exp["win"]) / sqrt(total * exp["win"] * (1 - exp["win"]))
        luck = 0.5 * erfc(-z / sqrt(2))
    by_dealer = []
    for d in range(2, 12):
        rows = [h for h in hands if h["dealer"] and h["dealer"][0] == d]
        by_dealer.append([d] + [sum(h["result"] == k for h in rows) for k in ("win", "push", "lose")])
    cards = [c for h in hands if h["ok"] for c in h["player"] + h["dealer"]]
    seen = [[c, cards.count(c), len(cards) * (4 if c == 10 else 1) / 13] for c in range(2, 12)]
    count = [sum(1 if c <= 6 else -1 if c >= 10 else 0 for c in h["player"] + h["dealer"])
             for h in hands if h["ok"]]
    return dict(n=n, total=total, exp=exp, followed=followed, decided=decided, luck=luck,
                by_dealer=by_dealer, seen=seen, ncards=len(cards), shoe=correlation(count),
                tens=share, edge=sum(v * p for v, p in dist.items()), dist=sorted(dist.items()),
                deltas=[[h["time"], h["delta"], h["result"], h["total"], h["dealer_total"]]
                        for h in hands if h["delta"] is not None],
                hands=[[h["time"], h["player"], h["total"], h["dealer"], h["dealer_total"],
                        ", ".join(t["did"] for t in h["turns"]) or "–", h["result"], h["delta"]]
                       for h in hands[::-1]])


def correlation(x):
    """Link between one hand's card count and the next; clearly negative = small unshuffled deck."""
    a, b = x[:-1], x[1:]
    if len(a) < 3:
        return None
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va, vb = sum((v - ma) ** 2 for v in a), sum((v - mb) ** 2 for v in b)
    return sum((u - ma) * (v - mb) for u, v in zip(a, b)) / sqrt(va * vb) if va and vb else None


def build():
    with open(A.LOG, encoding="utf-8") as f:
        hands = parse(f)
    A.use_tens(A.learned_tens(hands))
    data = summary(hands)
    try:
        with open(A.STATS, encoding="utf-8") as f:
            data["chips"] = json.load(f).get("chips")
    except (OSError, ValueError):
        data["chips"] = None
    data["made"] = time.strftime("%Y-%m-%d %H:%M")
    with open(os.path.join(A.BUNDLE, "report_template.html"), encoding="utf-8") as f:
        page = f.read().replace("/*DATA*/null", json.dumps(data).replace("<", "\\u003c"))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page)
    return OUT


def test():
    dist = perfect()
    assert abs(sum(dist.values()) - 1) < 1e-9
    assert -0.02 < sum(v * p for v, p in dist.items()) < 0
    f = "(({}, {}), {}, {}, None) soft={} 9ms "
    log = ["10:00:00 (None, True, False, 1000) soft=False 9ms "]
    for p, d, e, t, s in ((11, 0, 0, 0, 1), (11, 6, 0, 0, 1), (14, 6, 0, 0, 1), (14, 6, 1, 1, 1),
                          (14, 6, 0, 0, 1), (12, 6, 0, 0, 0), (12, 6, 1, 0, 0), (12, 6, 0, 0, 0),
                          (12, 16, 0, 0, 0), (12, 26, 0, 0, 0)):
        log.append("10:00:01 " + f.format(p, d, bool(e), bool(t), bool(s)))
    log.append("2026-12-17 10:00:09 (None, True, False, 1010) soft=False 9ms win")
    bet = "10:00:00 (None, True, False, 900) soft=False 9ms "     # bet leaves while still betting
    assert parse([log[0], bet] + log[1:])[0]["delta"] == 10
    h, = parse(log)
    assert h["player"] == [11, 3, 8] and h["dealer"] == [6, 10, 10], h
    assert [t["did"] for t in h["turns"]] == ["hit", "stand"] and h["delta"] == 10 and h["ok"], h
    print("OK")


if __name__ == "__main__":
    test() if "--test" in sys.argv else print(build())

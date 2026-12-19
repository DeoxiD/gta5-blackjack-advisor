"""Every decision in advisor.log against the best move, for a normal deck and for the
tens share learned at this table. Run: python audit.py"""
import advisor as A
from report import parse


def value(t):
    opts = A.moves(t["p"], bool(t["soft"]), t["d"], t["double"])
    return opts[0][0], {m: (2 if m == A.DOUBLE else 1) * A.ev(o) for m, o in opts}


with open(A.LOG, encoding="utf-8") as f:
    hands = parse(f)
learned = A.learned_tens(hands)
turns = [(h, t) for h in hands for t in h["turns"]
         if t["soft"] is not None and t["did"] in (A.HIT, A.STAND, A.DOUBLE)]
miss = {}
for name, share in (("normal deck", A.NORMAL_TENS), (f"this table ({learned:.0%} tens)", learned)):
    A.use_tens(share)
    lost, bad = 0.0, []
    for h, t in turns:
        best, v = value(t)
        cost = v[best] - v[t["did"]]
        if cost > 1e-3:
            lost += cost
            bad.append(f"  {h['time']:>19}  {'soft ' if t['soft'] else ''}{t['p']} vs {t['d']}: played "
                       f"{t['did'].upper()}, best {best.upper()} (-{cost * 100:.1f}% of bet) -> {h['result']}")
    print(f"{name}: {len(turns) - len(bad)} of {len(turns)} best; mistakes cost {lost * 100:.0f}% of one bet")
    print("\n".join(bad) or "  none", "\n")
print(f"{len(hands)} hands; {sum(len(h['turns']) for h in hands) - len(turns)} decisions unclear in the log.")


def rules(hands):
    """What the recorded hands say about the table rules the odds assume."""
    bj = [h["delta"] for h in hands if len(h["player"]) == 2 and h["total"] == 21 and h["delta"]]
    print(f"\nRULES (from {len(hands)} hands)")
    print(f"  Blackjack pays (100 bet = 150 for 3:2): {bj}")
    dealer_bj = [h for h in hands if len(h["dealer"]) == 2 and h["dealer_total"] == 21]
    acted = sum(bool(h["turns"]) for h in dealer_bj)
    print(f"  Dealer blackjacks: {len(dealer_bj)}, you got to act in {acted} "
          f"-> {'dealer peeks' if not acted else 'NO peek?'} (advisor assumes peek={A.PEEK})")
    stood = hit = 0
    for h in hands:
        t, s = 0, False
        for i, c in enumerate(h["dealer"]):
            if c is None:
                break
            t, s = A.add(t, s, c)
            if t == 17 and s and i:
                stood += i == len(h["dealer"]) - 1
                hit += i < len(h["dealer"]) - 1
                break
    print(f"  Dealer on soft 17: stood {stood}x, drew {hit}x (advisor assumes stand)")
    offered = sorted({h["turns"][0]["p"] for h in hands if h["turns"] and h["turns"][0]["double"]})
    print(f"  Double offered on first two cards totalling: {offered}")
    das = sum(h["result"] == "?" and t["double"] for h in hands for t in h["turns"][1:])
    print(f"  Double offered after a split: {das}x (advisor assumes allowed={A.DAS})")


rules(hands)

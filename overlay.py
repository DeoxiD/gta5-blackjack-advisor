"""Overlay picture for the blackjack advisor, in the style of the GTA V menus:
render(state) -> PIL image. Pure drawing."""
import os
from PIL import Image, ImageDraw, ImageFont

W, H = 380, 444
SS = 3                                   # drawn 3x larger, then shrunk = smooth edges
STATS = (190, 408, 278, 438)             # click areas
RESET = (284, 408, 372, 438)
AUTO = (14, 408, 96, 438)
MART = (100, 408, 184, 438)          # Martingale bets on/off (AUTO only)
CLOSE = (346, 4, 376, 34)

BLACK, BODY, ROW = "#000000", "#101213", "#1c2022"
TEXT, DIM, WHITE = "#f2f2f2", "#a9afb3", "#ffffff"
GREEN, RED, BLUE, YELLOW, GREY = "#72cc72", "#f0625f", "#5db6e5", "#f0c850", "#80868a"
MOVES = {"hit": ("HIT", "Enter", BLUE), "stand": ("STAND", "Space", YELLOW),
         "double": ("DOUBLE", "Tab", "#b98ce0"),
         "split": ("SPLIT", "F", "#ff9d5c")}
FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
_cache = {}


def font(size, style="SemiBold SemiCondensed"):
    key = (size, style)
    if key not in _cache:
        if style == "suits":
            _cache[key] = ImageFont.truetype(os.path.join(FONTS, "seguisym.ttf"), size * SS)
        else:
            _cache[key] = ImageFont.truetype(os.path.join(FONTS, "bahnschrift.ttf"), size * SS)
            _cache[key].set_variation_by_name(style)
    return _cache[key]


def signed(n):
    return f"{'+' if n > 0 else '–' if n < 0 else ''}{abs(n):,}"


def banner():
    """Casino-felt header with oversized card suits."""
    if "banner" not in _cache:
        im = Image.new("RGB", (W * SS, 66 * SS))
        d = ImageDraw.Draw(im)
        for x in range(W * SS):
            k = x / (W * SS)
            d.line([x, 0, x, 66 * SS], fill=(int(8 + 14 * k), int(44 + 48 * k), int(30 + 30 * k)))
        for i, suit in enumerate("♠♥♣♦"):
            d.text(((190 + i * 46) * SS, 34 * SS), suit, font=font(56, "suits"),
                   fill=(34, 108, 72), anchor="mm")
        _cache["banner"] = im
    return _cache["banner"]


def render(s):
    """s: hand=None|(p, d, soft, options, alt), title, note, note_kind,
    win/push/lose/missed, start, chips (settled), live (on screen now), history, confirm."""
    im = Image.new("RGB", (W * SS, H * SS), BODY)
    im.paste(banner(), (0, 0))
    d = ImageDraw.Draw(im)

    def text(x, y, t, size, color=TEXT, anchor="lm", style="SemiBold SemiCondensed"):
        d.text((x * SS, y * SS), t, font=font(size, style), fill=color, anchor=anchor)
        return d.textlength(t, font=font(size, style)) / SS

    def box(x0, y0, x1, y1, fill):
        d.rectangle([x0 * SS, y0 * SS, x1 * SS - 1, y1 * SS - 1], fill=fill)

    def key(x, y, t):                    # the white key caps of the game's button prompts
        w = d.textlength(t, font=font(15)) / SS + 14
        d.rounded_rectangle([x * SS, (y - 11) * SS, (x + w) * SS, (y + 11) * SS], 3 * SS, WHITE)
        text(x + w / 2, y, t, 15, BLACK, "mm")

    n = s["win"] + s["push"] + s["lose"]
    text(14, 35, "Blackjack", 42, WHITE, style="Bold Condensed")
    text(361, 18, "×", 22, WHITE, "mm")
    box(0, 66, W, 94, BLACK)
    text(14, 80, "AUTO" if s.get("auto") else "ADVISOR", 16, GREEN if s.get("auto") else BLUE)
    text(W - 14, 80, f"{n} HANDS" + (f", {s['missed']} NOT READ" if s["missed"] else ""), 16, BLUE, "rm")

    # --- what to do now
    if s["hand"] and s.get("split"):         # two hands: advice for each, left to right
        dealer = s["hand"][1]
        for i, (total, best) in enumerate(s["split"]):
            y = 128 + i * 66
            name, cap, color = MOVES[best[0]] if best else ("BUST", "", RED) if total else ("?", "", DIM)
            text(14, y, name, 40, color, style="Bold Condensed")
            if best:
                key(150, y, cap)
            text(W - 14, y - 6, f"{total or '?'} vs {'A' if dealer == 11 else dealer}", 28, TEXT, "rm", "Bold Condensed")
            label = f"hand {i + 1}" + (", played first" if i else "")
            text(W - 14, y + 18, label + (f",  {best[1][0]:.0%} win" if best else
                                         ",  total hidden by cards" if not total else ""), 15, DIM, "rm")
        text(14, 236, "Split: you press the keys, AUTO waits" if s.get("auto") else
             "Play the move for the hand you are asked about", 15, YELLOW)
    elif s["hand"]:
        p, dealer, soft, options, alt = s["hand"]
        move, odds = options[0]
        name, cap, color = MOVES[move]
        text(14, 126, name, 52, color, style="Bold Condensed")
        text(W - 14, 121, f"{p} vs {'A' if dealer == 11 else dealer}", 32, TEXT, "rm", "Bold Condensed")
        key(14, 166, cap)
        text(W - 14, 166, "two hands: check the total" if s.get("split") else
             "soft hand, ace is 11" if soft else "you vs dealer", 15,
             YELLOW if s.get("split") else DIM, "rm")
        x, gap = 14.0, 2
        for share, col in zip(odds, (GREEN, GREY, RED)):
            w = share * (W - 28 - 2 * gap)
            if w >= 1:
                box(x, 186, x + w, 194, col)
            x += w + gap
        a = text(14, 211, f"{odds[0]:.0%}", 22, GREEN)
        text(19 + a, 212, "win", 15, DIM)
        text(W / 2, 212, f"{odds[1]:.0%} push", 15, DIM, "mm")
        a = text(W - 14, 212, "lose", 15, DIM, "rm")
        text(W - 19 - a, 211, f"{odds[2]:.0%}", 22, RED, "rm")
        if alt:
            text(14, 236, f"If your ace counts as 11: {MOVES[alt][0]} ({MOVES[alt][1]})", 15, YELLOW)
        else:
            rest = ",  ".join(f"{MOVES[m][0].lower()} wins {o[0]:.0%}" for m, o in options[1:])
            text(14, 236, rest and "Instead: " + rest, 15, DIM)
    else:
        text(W / 2, 158 if s["note"] else 172, s["title"], 30, TEXT, "mm", "Bold Condensed")
        if s["note"]:
            color = {"win": GREEN, "lose": RED}.get(s["note_kind"], DIM)
            text(W / 2, 192, s["note"], 18, color, "mm")

    # --- chips
    box(0, 252, W, 346, ROW)
    text(14, 268, "Chips won or lost", 15, DIM)
    if s["chips"] is None:
        text(14, 300, "Shown at the bet screen", 18, DIM)
    else:
        live = s["live"] if s["live"] is not None else s["chips"]
        in_play = max(0, s["chips"] - live)          # bet is out, hand not settled yet
        net = max(live, s["chips"]) - s["start"]
        text(14, 298, signed(net), 40, GREEN if net > 0 else RED if net < 0 else TEXT,
             style="Bold Condensed")
        text(14, 330, f"Started {s['start']:,},  now {live:,}" +
             (f",  {in_play:,} in play" if in_play else ""), 15, DIM)
        pts = s["history"][-60:]
        if len(pts) > 1:
            x0, y0, x1, y1 = 206, 268, W - 18, 312
            lo, hi = min(pts + [s["start"]]), max(pts + [s["start"]])
            fy = lambda v: y1 - (v - lo) / ((hi - lo) or 1) * (y1 - y0)
            base = fy(s["start"])
            d.line([x0 * SS, base * SS, x1 * SS, base * SS], fill=GREY, width=SS)
            line = [((x0 + i * (x1 - x0) / (len(pts) - 1)) * SS, fy(v) * SS) for i, v in enumerate(pts)]
            d.line(line, fill=WHITE, width=2 * SS, joint="curve")
            ex, ey = line[-1]
            d.ellipse([ex - 3 * SS, ey - 3 * SS, ex + 3 * SS, ey + 3 * SS], fill=WHITE)

    # --- record
    for x, k, label, color in ((14, "win", "won", GREEN), (142, "push", "push", TEXT),
                               (258, "lose", "lost", RED)):
        a = text(x, 372, str(s[k]), 28, color, style="Bold Condensed")
        b = text(x + a + 6, 374, label, 15, DIM)
        if n:
            text(x + a + b + 12, 374, f"{s[k] / n:.0%}", 15)

    # --- buttons
    box(0, 400, W, H, BLACK)
    box(*AUTO, GREEN if s.get("auto") else ROW)
    text(55, 423, "AUTO ON" if s.get("auto") else "AUTO OFF", 15, BLACK if s.get("auto") else TEXT, "mm")
    box(*MART, YELLOW if s.get("mart") else ROW)
    text(142, 423, "MART ON" if s.get("mart") else "MART OFF", 15, BLACK if s.get("mart") else TEXT, "mm")
    box(*STATS, ROW)
    text(234, 423, "Statistics", 15, TEXT, "mm")
    box(*RESET, RED if s["confirm"] else ROW)
    text(328, 423, "Sure?" if s["confirm"] else "Reset", 15, BLACK if s["confirm"] else TEXT, "mm")
    return im.resize((W, H), Image.LANCZOS)

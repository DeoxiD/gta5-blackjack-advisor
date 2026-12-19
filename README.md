# Blackjack Advisor for GTA 5 (Majestic RP)

An on-screen helper for the casino blackjack table on the **Majestic RP** GTA 5 server.
It reads the totals the game prints on screen (`У вас [11] , У дилера [10]`), works out the
best move from the exact odds of every move, and shows it in an overlay together with
your chips, wins and losses. An optional **AUTO** mode presses the keys for you.

> **Final version — no further updates.** 1.0.0 is the last release of this project:
> there will be no new versions, fixes or support. If the game's casino screen changes,
> the advisor may stop reading it. You are free to fork and change it under the MIT license.

![The advisor over the game](docs/gameplay.jpg)

*The advisor in AUTO mode at the table (chip numbers are example data).*

> **Read this first.** Blackjack has a house edge. The advisor plays perfect basic strategy,
> which only makes the loss as small as it can be — about 0.5–2.5 % of every bet over time.
> It will not make you rich, and no betting system (Martingale included) changes that.
> Automated play may break your server's rules: using AUTO is at your own risk.

## What it shows

![Overlay states: stand, double, split, AUTO with Martingale](docs/overlay_states.png)

| Part | Meaning |
|---|---|
| **Move** (`HIT` / `STAND` / `DOUBLE` / `SPLIT`) | The best move and the key to press (Enter, Space, Tab, F) |
| `16 vs 10` | Your total against the dealer's card; "soft" when an ace counts as 11 |
| Green / grey / red bar | Chance to win / push / lose with that move |
| `Instead:` | How the other moves would do |
| Two hands | After a split both hands are advised side by side; the game plays hand 2 first |
| Chips won or lost | Result since you started, with a small chart, read from the chip counter |
| Won / push / lost | Hand record with percentages |

Buttons:

- **AUTO ON/OFF** — the advisor presses the keys itself (only while GTA is the active
  window) and places the bet at the bet screen. AUTO never splits; on a split it waits for you.
- **MART ON/OFF** — in AUTO, bets follow a Martingale ladder on the table's bet steps
  (10–100 by 10, then 150–500 by 50) and stop when the next bet would pass 500 or your chips.
  Off = a flat 10-chip bet.
- **Statistics** — opens a full report in the browser.
- **Reset** — starts the count from zero (press twice).

## Statistics report

![Statistics report](docs/statistics.png)

*Example report made from 220 simulated hands played with the advisor's moves.*

The report (`report.html`) is built from every logged hand: the chip curve, how often the
best move was played, a simulator ("what would it take to win X with Y chips?"), your
results against the expected odds, and a breakdown by dealer card.

## Download and run (Windows)

1. Download **`BlackjackAdvisor-vX.Y.Z-win64.zip`** from
   [Releases](../../releases/latest) and unzip it anywhere.
2. Start GTA 5 in **1920×1080** (borderless or windowed works best) and sit at the blackjack table.
3. Run `BlackjackAdvisor.exe`. The overlay appears in the top-left corner.
4. During the first hand the advisor finds the table text by itself and saves the
   positions to `settings.json` next to the exe. Delete that file to search again
   (for example after changing resolution).

If GTA runs **as administrator**, run the advisor as administrator too — Windows drops key
presses from a normal program into an elevated one.
Some antivirus programs flag unsigned PyInstaller programs; the folder version is used for
that reason. You can always build it yourself from the source below.

Files written next to the exe: `stats.json` (your results), `advisor.log` (every reading
and hand), `auto.log` (keys AUTO sent), `unreadable/` (up to 100 screen crops it could not read).

## Run from source (install with requirements.txt)

1. Install **Python 3.10** (64-bit) from [python.org](https://www.python.org/downloads/).
   During setup tick **"Add python.exe to PATH"**.
2. Download this repository: green **Code** button → **Download ZIP**, unzip it
   (or `git clone https://github.com/DeoxiD/gta5-blackjack-advisor.git`).
3. Open a command prompt in that folder (type `cmd` in the Explorer address bar) and run:

   ```bat
   python -m venv venv
   venv\Scripts\python -m pip install -r requirements.txt
   ```

   This creates a private Python folder `venv` and installs the four packages from
   [`requirements.txt`](requirements.txt): `numpy`, `opencv-python-headless`, `mss`, `pillow`
   (exact versions the advisor was tested with).
4. Check that it works: `venv\Scripts\python advisor.py --test` must print
   `OK: 89 real screens read correctly`.
5. Start it with **`advisor.bat`** (double-click) while GTA is open at the blackjack table.

To build your own exe: run `build.bat` (needs [uv](https://docs.astral.sh/uv/)); it creates
`..\GTA5BlackJack\BlackjackAdvisor.exe`.

| File | What it does |
|---|---|
| `advisor.py` | Screen reader, odds engine, AUTO keys, overlay window |
| `overlay.py` | Draws the overlay picture |
| `report.py`, `report_template.html` | Builds `report.html` (the Statistics button) |
| `audit.py` | Checks every logged decision against the best move and the table rules |
| `snap.py` | Takes GTA screenshots for debugging (only while GTA is in front) |
| `advisor_data.npz` | Digit templates and real test screens |
| `build.bat` | Builds the exe (PyInstaller, folder version) into `..\GTA5BlackJack` |

Self-checks: `python advisor.py --test` (reads 89 real screens) and `python report.py --test`.

## How it works

- **Reading:** the screen is captured with `mss`; the white HUD text is matched against
  digit templates with OpenCV. No memory reading, no injection — only what you see.
- **Odds:** exact probabilities for an infinite deck, with the share of ten-value cards
  learned from the cards actually seen at the table, and the table's rules —
  blackjack pays 3:2, the dealer peeks, stands on soft 17, double on any two cards and after
  a split. These rules were confirmed from the logged hands (`audit.py` prints them).
- **AUTO:** keys are sent with the Windows `SendInput` API, only when `gta5.exe` is the
  foreground window, one press per new reading.

## License

[MIT](LICENSE). Not affiliated with Rockstar Games or Majestic RP.

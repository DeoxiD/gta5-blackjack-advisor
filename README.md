<p align="center">
  <a href="../../releases/latest"><img src="docs/hero.jpg" alt="Blackjack Advisor for GTA 5 Majestic RP — played perfectly" width="100%"></a>
</p>

<p align="center">
  <a href="../../releases/latest"><img src="https://img.shields.io/badge/Download-v1.1.0-f4f4f2?style=for-the-badge&labelColor=0b0c0c" alt="Download v1.1.0"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-34d399?style=for-the-badge&labelColor=0b0c0c" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/Python-3.10-e0b552?style=for-the-badge&labelColor=0b0c0c" alt="Python 3.10">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-9a9e9b?style=for-the-badge&labelColor=0b0c0c" alt="MIT license"></a>
</p>

<h1 align="center">GTA 5 Blackjack Bot &amp; Advisor — Majestic RP casino</h1>

<p align="center">
  <a href="https://deoxid.github.io/gta5-blackjack-advisor/"><img src="docs/promo.gif" alt="GTA 5 blackjack advisor video: overlay shows the best move at the Majestic RP casino table" width="100%"></a>
  <br><b><a href="https://deoxid.github.io/gta5-blackjack-advisor/">▶ Watch the video with sound</a></b> &nbsp;·&nbsp; <a href="docs/promo.mp4">MP4</a>
</p>

<p align="center">
  <a href="#what-it-does">What it does</a> &nbsp;·&nbsp;
  <a href="#download-and-run-windows">Download</a> &nbsp;·&nbsp;
  <a href="#run-from-source-install-with-requirementstxt">Install from source</a> &nbsp;·&nbsp;
  <a href="#how-it-works">How it works</a>
</p>

<br>

An on-screen advisor for the casino blackjack table on the **Majestic RP** GTA 5 server.
It reads the totals the game prints (`У вас [11] , У дилера [10]`), works out the best move
from the exact odds of every move, and shows it in an overlay with your chips, wins and
losses. An optional **AUTO** mode presses the keys for you.

> [!IMPORTANT]
> **Final version — no further updates.** 1.1.0 is the last release of this project:
> there will be no new versions, fixes or support. If the game's casino screen changes,
> the advisor may stop reading it. You are free to fork and change it under the MIT license.

> [!WARNING]
> Blackjack has a house edge. The advisor plays perfect basic strategy, which only makes the
> loss as small as it can be — about 0.5–2.5 % of every bet over time. It will not make you
> rich, and no betting system changes that. Automated play may break
> your server's rules: using AUTO is at your own risk.

<br>

## What it does

<p align="center"><img src="docs/features.jpg" alt="Features: best move with odds, AUTO mode, screen-only reading, statistics" width="100%"></p>

<p align="center"><img src="docs/showcase_game.jpg" alt="The advisor over the blackjack table in AUTO mode" width="100%"></p>
<p align="center"><sub>AUTO mode at the table. Chip numbers are example data.</sub></p>

### The overlay, part by part

<p align="center"><img src="docs/overlay_states.png" alt="Overlay states: hit, double, AUTO playing a split, AUTO placing the bet" width="100%"></p>

| Part | Meaning |
|---|---|
| **Move** (`HIT` / `STAND` / `DOUBLE` / `SPLIT`) | The best move and the key to press (Enter, Space, Tab, F) |
| `16 vs 10` | Your total against the dealer's card; "soft" when an ace counts as 11 |
| Green / grey / red bar | Chance to win / push / lose with that move |
| `Instead:` | How the other moves would do |
| Two hands | After a split both hands are advised side by side; the game plays hand 2 first |
| Chips won or lost | Result since you started, with a small chart, read from the chip counter |
| Won / push / lost | Hand record with percentages |

| Button | What it does |
|---|---|
| **AUTO ON/OFF** | Plays every hand itself, splits included (only while GTA is the active window), and places the bet you set with the arrows. |
| **Statistics** | Opens the full report in the browser. |
| **Reset** | Starts the count from zero (press twice). |

### Statistics report

<p align="center"><img src="docs/showcase_report.jpg" alt="Statistics report" width="100%"></p>
<p align="center"><sub>Example report from 220 simulated hands played with the advisor's moves.</sub></p>

Built from every logged hand: the chip curve, how often the best move was played, a simulator
("what would it take to win X with Y chips?"), your results against the expected odds, and a
breakdown by dealer card. <a href="docs/statistics.png">Full page</a>.

<br>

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

Self-checks: `python advisor.py --test` (reads 89 real screens, checks AUTO split play) and `python report.py --test`.

## How it works

- **Reading:** the screen is captured with `mss`; the white HUD text is matched against
  digit templates with OpenCV. No memory reading, no injection — only what you see.
- **Odds:** exact probabilities for an infinite deck, with the share of ten-value cards
  learned from the cards actually seen at the table, and the table's rules —
  blackjack pays 3:2, the dealer peeks, stands on soft 17, double on any two cards and after
  a split. These rules were confirmed from the logged hands (`audit.py` prints them).
- **AUTO:** keys are sent with the Windows `SendInput` API, only when `gta5.exe` is the
  foreground window, one press per new reading. After a split the game plays hand 2 (the
  `и [..]` total) first, then hand 1. Hand 2's total is printed over its cards and is often
  hidden, but only AUTO's own keys change it, so AUTO acts only on a total read after its last
  key and waits while it is hidden. The bet is not changed: AUTO presses Enter on whatever bet
  you set with the arrows.

## License

[MIT](LICENSE). Not affiliated with Rockstar Games or Majestic RP.

## Changes

- **1.1.0** (final) — AUTO plays split hands (hand 2 first, then hand 1). Martingale removed:
  AUTO bets the amount you set.
- **1.0.0** — first public version.

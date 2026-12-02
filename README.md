# Do stars shine brighter on Christmas Day?

An interactive, scroll-driven story of NBA Christmas Day scoring, 2000–2025. It compares every
player's Christmas scoring with how the same player scored in the rest of those seasons.

The site is a single static page, so it hosts on GitHub Pages with no server and no build step on GitHub.

## What's in this folder

| Path | What it is |
| --- | --- |
| `build_dashboard.py` | Reads the project CSVs and writes the site |
| `template.html` | The page: design, copy, charts and interactions (vanilla HTML, CSS, JS, no libraries) |
| `data/` | Inputs. `dashboard_data.json` is a 63 KB cache so you can rebuild without the 115 MB log file |
| `docs/` | The built site. This is what GitHub Pages serves |

## Publish on GitHub Pages

1. Create a GitHub repository and push this folder to it (`git add . && git commit -m "Dashboard" && git push`).
2. In the repository, open **Settings → Pages**.
3. Under **Build and deployment**, set **Source** to **Deploy from a branch**, choose your main branch and the **/docs** folder, then save.
4. After about a minute the site is live at `https://<your-username>.github.io/<repository-name>/`.

`docs/.nojekyll` is already there so GitHub serves the folder as-is. All links are relative, so the site works at a project URL.

## Rebuild after your data changes

```bash
pip install -r requirements.txt

# 1. Re-run your pipeline so the CSVs are fresh, then copy these into ./data:
#    christmas_rankings.csv, christmas_rankings_supplement.csv, christmas_games_derived.csv,
#    christmas_rankings_PR_view.csv, validation_log_final.csv
# 2. Also copy player_game_logs.csv into ./data (needed once, to refresh the slim cache)

python build_dashboard.py            # writes docs/index.html and refreshes data/dashboard_data.json
python build_dashboard.py --check    # prints every number the story quotes, for auditing
```

Open `docs/index.html` in a browser to preview (double-click works; nothing is fetched).
Commit `docs/` and `data/dashboard_data.json`; `player_game_logs.csv` is git-ignored because of its size.

## How the numbers get into the story

The builder embeds one JSON object in the page. Text in `template.html` is bound to it, for example
`<b data-bind="player:Carmelo Anthony.b" data-fmt="pct1">` renders his boost, and
`data-bind="pooled.pct"` renders the pooled change. If the data changes, the quoted figures change with it.

Things that are written by hand in `template.html` and should be re-read after a data refresh:

- The four player cards (`SPOT` in the script) and the story steps that name players
  (Carmelo Anthony, Nikola Jokić, Kyrie Irving, LeBron James, Kobe Bryant, Dwight Howard, Stephen Curry).
- Three sentences that state facts rather than computed values: Jokić's 56-point game being the
  third-highest Christmas score ever, Howard's two 2-point games in 2019 and 2021, and the four
  verification cards in the last section (108 of 108 games, 0 of 118 mismatches, 40 of 40 hand checks, 11 career totals).

## Design notes

- Dark and light sections alternate. Gold means a player scored more on Christmas, blue means less.
- The hero spotlight sweeps once on load, then follows the pointer. Everything else moves only as you scroll or interact.
- Respects `prefers-reduced-motion`. Charts have tooltips; the player explorer is fully keyboard-operable and works as the
  text alternative to the charts.
- Works down to phone width. On small screens the chart pins to the top while the text scrolls beneath it.
- No external requests: no CDN, fonts or analytics. The type is the system font stack.

## Data and checks

Regular-season player game logs from NBA Stats, 2000–01 to 2025–26. The downloads linked from the last section are copies of
the CSVs in `docs/data/`. `validation_log_final.csv` is the audit trail behind the "Every number was checked" section.

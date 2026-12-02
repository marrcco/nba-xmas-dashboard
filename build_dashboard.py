#!/usr/bin/env python3
"""
Build the "Which NBA superstars shine brighter on Christmas Day?" scrollytelling
dashboard as a static site you can host on GitHub Pages.

    python build_dashboard.py                       # uses ./data, writes ./docs
    python build_dashboard.py --data-dir ../output  # point at the pipeline output
    python build_dashboard.py --check               # print the numbers the story quotes

Inputs (from nba_christmas_analysis.py and the supplement step), in --data-dir:
    christmas_rankings.csv               main ranking (required)
    christmas_rankings_supplement.csv    z-scores, intervals, minutes (required)
    christmas_games_derived.csv          one row per Christmas game (required)
    player_game_logs.csv                 raw logs (large; only needed to rebuild the slim cache)
    dashboard_data.json                  slim cache written by this script. If the big logs
                                         are missing, it is used instead, so the repo stays small.
    christmas_rankings_PR_view.csv, validation_log_final.csv   copied to docs/data for download

Output:
    docs/index.html   one self-contained page (data embedded, no external requests)
    docs/data/*.csv   downloads linked from the page
    docs/.nojekyll    tells GitHub Pages to serve the folder as-is
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
MIN_GAMES = 5            # eligibility threshold used by the pipeline
STAR_PPG = 15.0          # "established scorer" line used in the story
Z_CRIT = 1.96
REQUIRED = ["christmas_rankings.csv", "christmas_rankings_supplement.csv", "christmas_games_derived.csv"]
DOWNLOADS = ["christmas_rankings.csv", "christmas_rankings_PR_view.csv",
             "christmas_rankings_supplement.csv", "validation_log_final.csv"]


def r(x, n=3):
    """Round for compact JSON; keeps None for NaN."""
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def load_logs(path: Path) -> pd.DataFrame:
    cols = ["PLAYER_ID", "PLAYER_NAME", "GAME_ID", "GAME_DATE", "TEAM_ABBREVIATION",
            "MATCHUP", "MIN", "PTS", "SEASON"]
    g = pd.read_csv(path, usecols=cols, dtype={"GAME_ID": str}, parse_dates=["GAME_DATE"])
    g["MIN"] = pd.to_numeric(g["MIN"], errors="coerce")
    g["PTS"] = pd.to_numeric(g["PTS"], errors="coerce")
    # Same appearance rule as the pipeline: minutes > 0, or points > 0.
    g = g[(g["MIN"].fillna(0) > 0) | (g["PTS"].fillna(0) > 0)].copy()
    g["PTS"] = g["PTS"].fillna(0)
    g["xmas"] = (g.GAME_DATE.dt.month == 12) & (g.GAME_DATE.dt.day == 25)
    return g


def build_payload(data_dir: Path) -> dict:
    rank = pd.read_csv(data_dir / "christmas_rankings.csv")
    sup = pd.read_csv(data_dir / "christmas_rankings_supplement.csv")
    derived = pd.read_csv(data_dir / "christmas_games_derived.csv")

    elig = rank[rank.eligibility_flag == "ELIGIBLE"]
    keep = ["player_id", "z", "boost_ci95_low_pct", "boost_ci95_high_pct", "significant_at_95",
            "xmas_mpg", "normal_mpg", "minutes_ratio"]
    m = elig.merge(sup[keep], on="player_id", how="left").sort_values("rank").reset_index(drop=True)

    logs = load_logs(data_dir / "player_game_logs.csv")
    ids = set(m.player_id)
    x = logs[logs.xmas & logs.PLAYER_ID.isin(ids)]

    # Normal-night PPG per player-season (Christmas excluded), for the matched seasons only.
    matched = x[["PLAYER_ID", "SEASON"]].drop_duplicates()
    normal = logs[~logs.xmas].merge(matched, on=["PLAYER_ID", "SEASON"])
    season_norm = (normal.groupby(["PLAYER_ID", "SEASON"])
                         .agg(ngp=("GAME_ID", "nunique"), npts=("PTS", "sum")).reset_index())
    season_norm["nppg"] = season_norm.npts / season_norm.ngp
    sn = {(a, b): c for a, b, c in zip(season_norm.PLAYER_ID, season_norm.SEASON, season_norm.nppg)}

    players = []
    for row in m.itertuples():
        games = []
        for g in x[x.PLAYER_ID == row.player_id].sort_values("GAME_DATE").itertuples():
            games.append({"y": int(g.GAME_DATE.year), "m": g.MATCHUP, "p": int(g.PTS),
                          "min": int(g.MIN) if pd.notna(g.MIN) else None,
                          "bn": r(sn.get((row.player_id, g.SEASON)), 2)})
        players.append({
            "id": int(row.player_id), "name": row.player_name, "rank": int(row.rank),
            "gp": int(row.xmas_games), "xp": r(row.xmas_ppg, 2), "np": r(row.normal_ppg, 2),
            "b": r(row.boost_pct, 2), "z": r(row.z, 2),
            "lo": r(row.boost_ci95_low_pct, 1), "hi": r(row.boost_ci95_high_pct, 1),
            "sig": bool(abs(row.z) > Z_CRIT), "mr": r(row.minutes_ratio, 3),
            "xm": r(row.xmas_mpg, 1), "nm": r(row.normal_mpg, 1), "games": games,
        })

    # Pooled effect: Christmas points vs what the same players normally score in those games.
    xg, xpts = m.xmas_games.sum(), m.xmas_points.sum()
    expected = (m.normal_ppg * m.xmas_games).sum()
    pooled = {
        "xmas_ppg": r(xpts / xg, 2), "expected_ppg": r(expected / xg, 2),
        "pct": r((xpts / expected - 1) * 100, 1), "median_boost": r(m.boost_pct.median(), 1),
        "up": int((m.boost_pct > 0).sum()), "down": int((m.boost_pct < 0).sum()),
        "xmas_mpg": r(m.xmas_mpg.mean(), 1), "normal_mpg": r(m.normal_mpg.mean(), 1),
        "r_minutes": r(np.corrcoef(m.minutes_ratio, m.boost_pct)[0, 1], 2),
        "n_sig": int((m.z.abs() > Z_CRIT).sum()),
        "n_star": int((m.normal_ppg >= STAR_PPG).sum()),
        "n_star_sig": int(((m.normal_ppg >= STAR_PPG) & (m.z.abs() > Z_CRIT)).sum()),
    }

    # The biggest Christmas scoring nights since 2000 (any player, not only eligible ones).
    top = logs[logs.xmas].sort_values(["PTS", "GAME_DATE"], ascending=[False, True]).head(10)
    top_games = [{"name": t.PLAYER_NAME, "pts": int(t.PTS), "y": int(t.GAME_DATE.year),
                  "m": t.MATCHUP, "min": int(t.MIN) if pd.notna(t.MIN) else None}
                 for t in top.itertuples()]

    derived["year"] = derived["date"].str[:4].astype(int)
    by_year = derived.groupby("year").size().reindex(range(2000, 2026), fill_value=0)

    payload = {
        "meta": {"first_year": 2000, "last_year": 2025, "games": int(len(derived)),
                 "christmases": int(by_year.gt(0).sum()), "eligible": int(len(m)),
                 "min_games": MIN_GAMES, "star_ppg": STAR_PPG,
                 "built": dt.date.today().isoformat()},
        "pooled": pooled, "players": players, "top_games": top_games,
        "games_by_year": [{"y": int(k), "n": int(v)} for k, v in by_year.items()],
    }
    return payload


def get_payload(data_dir: Path) -> dict:
    cache = data_dir / "dashboard_data.json"
    logs = data_dir / "player_game_logs.csv"
    if logs.exists():
        payload = build_payload(data_dir)
        cache.write_text(json.dumps(payload, ensure_ascii=True, separators=(",", ":")), encoding="utf-8")
        print(f"Wrote slim cache {cache} ({cache.stat().st_size/1024:.0f} KB)")
        return payload
    if cache.exists():
        print(f"player_game_logs.csv not found; using cached {cache.name}")
        return json.loads(cache.read_text(encoding="utf-8"))
    sys.exit("Need player_game_logs.csv (first build) or dashboard_data.json (later builds) in " + str(data_dir))


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #
def check(payload: dict) -> None:
    """Print the numbers quoted in the story so the copy can be audited."""
    p, ps = payload["pooled"], payload["players"]
    print("meta  :", payload["meta"])
    print("pooled:", p)
    ext = sorted(ps, key=lambda q: q["b"])
    ext20 = ext[:10] + ext[-10:]
    print("20 largest swings from players averaging < 12 ppg:", sum(q["np"] < 12 for q in ext20))
    print("significant:", [(q["name"], q["b"], q["z"]) for q in ps if q["sig"]])
    for n in ["Carmelo Anthony", "Nikola Jokić", "Kyrie Irving", "LeBron James", "Kobe Bryant",
              "Dwight Howard", "Stephen Curry"]:
        q = next((q for q in ps if q["name"] == n), None)
        print(f"  {n:16s}", None if q is None else (q["gp"], q["np"], q["xp"], q["b"], q["z"], q["lo"], q["hi"], q["mr"]))
    print("top games:", [(t["name"], t["pts"], t["y"]) for t in payload["top_games"]])


def build(data_dir: Path, out_dir: Path, template: Path) -> None:
    missing = [f for f in REQUIRED if not (data_dir / f).exists()]
    if missing:
        sys.exit(f"Missing in {data_dir}: {', '.join(missing)}")
    payload = get_payload(data_dir)
    html = template.read_text(encoding="utf-8")
    blob = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).replace("</", "<\\/")
    if "/*__DATA__*/null" not in html:
        sys.exit("template.html is missing the /*__DATA__*/null placeholder")
    html = html.replace("/*__DATA__*/null", blob)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")
    (out_dir / "data").mkdir(exist_ok=True)
    for f in DOWNLOADS:
        if (data_dir / f).exists():
            shutil.copy(data_dir / f, out_dir / "data" / f)
    print(f"Built {out_dir/'index.html'} ({(out_dir/'index.html').stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=str(HERE / "data"))
    ap.add_argument("--out", default=str(HERE / "docs"))
    ap.add_argument("--template", default=str(HERE / "template.html"))
    ap.add_argument("--check", action="store_true", help="print the numbers quoted in the story and exit")
    a = ap.parse_args()
    if a.check:
        check(get_payload(Path(a.data_dir)))
    else:
        build(Path(a.data_dir), Path(a.out), Path(a.template))

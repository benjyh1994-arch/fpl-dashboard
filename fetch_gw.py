import json
import os
import sys
import urllib.request

BASE = "https://fantasy.premierleague.com/api"
TEAM_IDS = [
    255162, 85529, 1272278, 801831, 1745160,
    7261470, 801798, 797402, 816187, 5812024,
]


def get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    gw = int(sys.argv[1])

    bootstrap = get_json(f"{BASE}/bootstrap-static/")
    players = {
        str(el["id"]): {
            "name": el["web_name"],
            "pos": el["element_type"],
            "team": el["team"],
        }
        for el in bootstrap["elements"]
    }

    live = get_json(f"{BASE}/event/{gw}/live/")
    gw_points = {
        str(item["id"]): int(item["stats"]["total_points"])
        for item in live["elements"]
    }

    picks_by_team = {}
    history_chips = {}
    for tid in TEAM_IDS:
        picks_data = get_json(f"{BASE}/entry/{tid}/event/{gw}/picks/")
        picks_by_team[str(tid)] = picks_data.get("picks", [])

        hist_data = get_json(f"{BASE}/entry/{tid}/history/")
        history_chips[str(tid)] = hist_data.get("chips", [])

    # 1) Save standalone players + points file (matches gw15_players_and_points.json shape)
    gw_players_path = f"gw{gw}_players_and_points.json"
    with open(gw_players_path, "w", encoding="utf-8") as f:
        json.dump(
            {"players": players, f"gw{gw}_points": gw_points},
            f,
            indent=2,
            ensure_ascii=False,
        )

    # 2) Merge into gw1_14_picks_and_points.json (or create if missing)
    bundle_path = "gw1_14_picks_and_points.json"
    if os.path.exists(bundle_path):
        with open(bundle_path, "r", encoding="utf-8") as f:
            bundle = json.load(f)
    else:
        bundle = {}

    bundle[f"gw{gw}"] = {
        "picks": picks_by_team,
        "points": gw_points,
        "chips": history_chips,
    }
    with open(bundle_path, "w", encoding="utf-8") as f:
        json.dump(bundle, f, indent=2, ensure_ascii=False)

    print(f"Saved {gw_players_path} and updated {bundle_path} for GW{gw}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python fetch_gw.py <gw>")
    main()

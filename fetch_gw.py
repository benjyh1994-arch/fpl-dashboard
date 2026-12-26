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

def parse_gws(arg: str) -> list[int]:
    if "-" in arg:
        start, end = map(int, arg.split("-"))
        return list(range(start, end + 1))
    return [int(arg)]

def main() -> None:
    gws = parse_gws(sys.argv[1])
    bundle_path = "gw1_14_picks_and_points.json"
    bundle = json.load(open(bundle_path, encoding="utf-8")) if os.path.exists(bundle_path) else {}

    bootstrap = get_json(f"{BASE}/bootstrap-static/")
    players = {
        str(el["id"]): {"name": el["web_name"], "pos": el["element_type"], "team": el["team"]}
        for el in bootstrap["elements"]
    }

    history_chips = {}
    for tid in TEAM_IDS:
        hist_data = get_json(f"{BASE}/entry/{tid}/history/")
        history_chips[str(tid)] = hist_data.get("chips", [])

    for gw in gws:
        live = get_json(f"{BASE}/event/{gw}/live/")
        gw_points = {str(item["id"]): int(item["stats"]["total_points"]) for item in live["elements"]}

        picks_by_team = {}
        for tid in TEAM_IDS:
            picks_data = get_json(f"{BASE}/entry/{tid}/event/{gw}/picks/")
            picks_by_team[str(tid)] = picks_data.get("picks", [])

        bundle[f"gw{gw}"] = {"picks": picks_by_team, "points": gw_points, "chips": history_chips}
        print(f"Fetched GW{gw}")

    with open(bundle_path, "w", encoding="utf-8") as f:
        json.dump(bundle, f, indent=2, ensure_ascii=False)

    last_gw = gws[-1]
    with open(f"gw{last_gw}_players_and_points.json", "w", encoding="utf-8") as f:
        json.dump({"players": players, f"gw{last_gw}_points": bundle[f"gw{last_gw}"]["points"]}, f, indent=2, ensure_ascii=False)

if __name__ == "__main__":
    main()

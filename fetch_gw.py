import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
import urllib.request

LEAGUE_ID = int(os.environ.get("FPL_LEAGUE_ID", "52528"))
OUT_FILE = Path("data/league_season_breakdown.json")
BASE_URL = "https://fantasy.premierleague.com/api"
HEADERS = {"User-Agent": "FPL-BI-GitHubAction/1.0"}


def fetch_json(url: str, retries: int = 4):
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            if attempt == retries:
                raise
            time.sleep(attempt * 2)


def main():
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    bootstrap = fetch_json(f"{BASE_URL}/bootstrap-static/")
    teams = {t["id"]: t["short_name"] for t in bootstrap["teams"]}
    positions = {p["id"]: p["singular_name_short"] for p in bootstrap["element_types"]}

    players_lookup = {
        str(el["id"]): {
            "id": el["id"],
            "name": el["web_name"],
            "team": teams.get(el["team"], ""),
            "position": positions.get(el["element_type"], ""),
            "price_m": round(el["now_cost"] / 10, 1),
        }
        for el in bootstrap["elements"]
    }

    # Paginate league standings
    managers = []
    page = 1
    while True:
        standings = fetch_json(f"{BASE_URL}/leagues-classic/{LEAGUE_ID}/standings/?page_standings={page}")
        for row in standings["standings"]["results"]:
            managers.append({
                "entry_id": row["entry"],
                "manager_name": row["player_name"],
                "team_name": row["entry_name"],
                "rank_total": row["total"],
            })
        if not standings["standings"]["has_next"]:
            break
        page += 1

    # Manager histories (hits, bank, value, chips)
    histories = {}
    for m in managers:
        eid = m["entry_id"]
        histories[str(eid)] = fetch_json(f"{BASE_URL}/entry/{eid}/history/")
        time.sleep(0.15)

    finished_ids = sorted(
        ev["id"] for ev in bootstrap["events"]
        if ev.get("finished") or ev.get("data_checked")
    )
    generated_at = datetime.now(timezone.utc).isoformat()

    rounds_data = {}
    for rnd in finished_ids:
        live = fetch_json(f"{BASE_URL}/event/{rnd}/live/")
        live_elements = live.get("elements", [])
        live_map = {el["id"]: el for el in live_elements}

        picks_by_entry = {}
        manager_breakdowns = []

        for m in managers:
            eid = m["entry_id"]
            eid_str = str(eid)
            pick_bundle = fetch_json(f"{BASE_URL}/entry/{eid}/event/{rnd}/picks/")
            picks_by_entry[eid_str] = pick_bundle
            time.sleep(0.12)

            hist = histories.get(eid_str, {})
            cur = next((r for r in hist.get("current", []) if r.get("event") == rnd), {})
            chip_obj = next((c for c in hist.get("chips", []) if c.get("event") == rnd), None)

            autosubs = pick_bundle.get("automatic_subs", [])
            sub_in = {s.get("element_in") for s in autosubs}
            sub_out = {s.get("element_out") for s in autosubs}

            squad = []
            gross_points = 0
            bench_raw_points = 0
            captain = None
            vice_captain = None

            for pk in pick_bundle.get("picks", []):
                pid = pk.get("element")
                p_info = players_lookup.get(str(pid), {"name": str(pid), "team": "", "position": ""})
                live_row = live_map.get(pid, {})
                stats = live_row.get("stats", {})

                raw_pts = int(stats.get("total_points", 0) or 0)
                mult = int(pk.get("multiplier", 0) or 0)
                pts = raw_pts * mult

                if pk.get("is_captain"):
                    captain = p_info["name"]
                if pk.get("is_vice_captain"):
                    vice_captain = p_info["name"]

                if mult > 0:
                    gross_points += pts
                else:
                    bench_raw_points += raw_pts

                squad.append({
                    "id": pid,
                    "name": p_info["name"],
                    "team": p_info["team"],
                    "position": p_info["position"],
                    "slot": pk.get("position"),
                    "multiplier": mult,
                    "is_captain": bool(pk.get("is_captain")),
                    "is_vice_captain": bool(pk.get("is_vice_captain")),
                    "subbed_in": pid in sub_in,
                    "subbed_out": pid in sub_out,
                    "raw_points": raw_pts,
                    "points": pts,
                    "minutes": int(stats.get("minutes", 0) or 0),
                    "bps": int(stats.get("bps", 0) or 0),
                    "bonus": int(stats.get("bonus", 0) or 0),
                    "explain": live_row.get("explain", []),
                })

            hit_cost = int(cur.get("event_transfers_cost", 0) or 0)
            net_points = gross_points - hit_cost

            manager_breakdowns.append({
                "entry_id": eid,
                "manager_name": m["manager_name"],
                "team_name": m["team_name"],
                "active_chip": chip_obj.get("name") if chip_obj else None,
                "captain": captain,
                "vice_captain": vice_captain,
                "transfers": int(cur.get("event_transfers", 0) or 0),
                "hit_cost": hit_cost,
                "gross_points": gross_points,
                "net_points": net_points,
                "cumulative_total": cur.get("total_points"),
                "bench_raw_points": bench_raw_points,
                "autosubs_count": len(autosubs),
                "automatic_subs": autosubs,
                "bank_m": round(cur.get("bank", 0) / 10, 1) if cur.get("bank") is not None else None,
                "value_m": round(cur.get("value", 0) / 10, 1) if cur.get("value") is not None else None,
                "squad": squad,
            })

        manager_breakdowns.sort(key=lambda r: (r["net_points"], r["gross_points"]), reverse=True)
        leader_net = manager_breakdowns[0]["net_points"] if manager_breakdowns else 0
        for idx, row in enumerate(manager_breakdowns, start=1):
            row["rank_round"] = idx
            row["gap_to_leader"] = row["net_points"] - leader_net

        rounds_data[str(rnd)] = {
            "round": rnd,
            "chip_filter_rule": "event == round",
            "breakdowns": manager_breakdowns,
            "raw_live_elements": live_elements,
            "raw_picks_by_entry": picks_by_entry,
        }

    season_payload = {
        "meta": {
            "league_id": LEAGUE_ID,
            "generated_at": generated_at,
            "completed_rounds": finished_ids,
            "latest_round": finished_ids[-1] if finished_ids else 0,
            "manager_count": len(managers),
        },
        "managers": managers,
        "players_lookup": players_lookup,
        "histories": histories,
        "rounds": rounds_data,
    }

    # Compact JSON keeps season-to-date size manageable for Git & uploads
    OUT_FILE.write_text(json.dumps(season_payload, separators=(",", ":")))


if __name__ == "__main__":
    main()

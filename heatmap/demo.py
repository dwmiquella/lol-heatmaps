"""Deterministic, fictional examples. No player identifiers or API calls."""

import random


def demo_games(seed=42):
    rng = random.Random(seed)
    objective_rng = random.Random(seed + 1)  # separate, so positions do not depend on it
    games = []
    for i in range(12):
        champ, role = [("Ahri", "MIDDLE"), ("Jinx", "BOTTOM"), ("Lux", "UTILITY")][i % 3]
        team = 100 if i % 2 == 0 else 200
        dur = (25 + i) * 60
        pos = []
        for minute in range(dur // 60 + 1):
            x = max(500, min(14000, 2000 + minute * 270 + rng.randint(-2200, 2200)))
            y = max(500, min(14000, x + rng.randint(-1800, 1800)))
            if role == "BOTTOM":
                y = max(900, y - 4500)
            pos.append([minute * 60000, *((x, y) if team == 100 else (14870 - y, 14870 - x))])
        events = [[t, x, y, rng.choice(["k", "d", "a"])] for t, x, y in pos[3::2]]
        objectives = [
            [minute * 60000 + 30000, *place, kind, objective_rng.choice([100, 200])]
            for minute, kind, place in [
                (6, "dragon", (9866, 4414)),
                (8, "grubs", (5007, 10471)),
                (12, "dragon", (9866, 4414)),
                (15, "herald", (5007, 10471)),
                (17, "turret", (5846, 6396)),
                (18, "dragon", (9866, 4414)),
                (24, "baron", (5007, 10471)),
            ]
        ]
        for objective in objectives:
            if objective[3] == "turret" and objective[4] == 100:  # blue destroys the red turret
                objective[1:3] = [8955, 8510]
        counts = {k: sum(e[3] == k for e in events) for k in ("k", "d", "a")}
        games.append(
            {
                "id": f"demo-{i}",
                "puuid": "fictional-demo",
                "pid": 1,
                "champ": champ,
                "role": role,
                "team": team,
                "win": i % 3 != 0,
                "queue": 420,
                "patch": "fictional",
                "dur": dur,
                "pos": pos,
                "ev": events,
                "obj": objectives,
                **counts,
                "cs": 130 + i * 6,
                "gold": 10000 + i * 200,
                "dmg": 17000 + i * 700,
                "vis": 18 + i * 2,
                "kp": 0.48 + i / 100,
            }
        )
    return games

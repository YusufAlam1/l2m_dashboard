"""
NBA L2M Report Dashboard
Flask app serving interactive analysis of Last Two Minute reports.
"""

from flask import Flask, jsonify, render_template, request

from l2m_app.data import TABLE, get_db

app = Flask(__name__)


def _where_clause(params: dict) -> tuple[str, list]:
    """Build a WHERE clause from optional filter params."""
    clauses = []
    values = []

    if params.get("season"):
        clauses.append("season = ?")
        values.append(params["season"])
    if params.get("playoff"):
        clauses.append("playoff = ?")
        values.append(params["playoff"])
    if params.get("team"):
        clauses.append("(home = ? OR away = ?)")
        values.extend([params["team"], params["team"]])
    if params.get("call"):
        clauses.append("call = ?")
        values.append(params["call"])

    where = " AND ".join(clauses)
    if where:
        where = "WHERE " + where
    return where, values


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------

@app.route("/api/meta")
def api_meta():
    """Return filter options and summary stats."""
    conn = get_db()
    seasons = [r[0] for r in conn.execute(
        f"SELECT DISTINCT season FROM {TABLE} WHERE season IS NOT NULL ORDER BY season"
    ).fetchall()]
    teams = [r[0] for r in conn.execute(
        f"SELECT DISTINCT home FROM {TABLE} WHERE home IS NOT NULL AND home != '' ORDER BY home"
    ).fetchall()]
    calls = [r[0] for r in conn.execute(
        f"SELECT DISTINCT call FROM {TABLE} WHERE call IS NOT NULL AND call != '' AND call != 'NA' ORDER BY call"
    ).fetchall()]
    date_range = conn.execute(
        f"SELECT MIN(date), MAX(date) FROM {TABLE}"
    ).fetchone()
    total_rows = conn.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]
    total_games = conn.execute(
        f"SELECT COUNT(DISTINCT gid) FROM {TABLE}"
    ).fetchone()[0]
    return jsonify({
        "seasons": seasons,
        "teams": teams,
        "calls": calls,
        "date_range": [date_range[0], date_range[1]],
        "total_calls": total_rows,
        "total_games": total_games,
    })


@app.route("/api/call-types")
def api_call_types():
    """
    Main call type accuracy/recognition table.
    Uses type2 (normalized) for grouping.
    Supports filters: season, playoff, team, call, min_sample.
    """
    params = {
        "season": request.args.get("season"),
        "playoff": request.args.get("playoff"),
        "team": request.args.get("team"),
        "call": request.args.get("call"),
    }
    min_sample = int(request.args.get("min_sample", 20))
    where, values = _where_clause(params)

    conn = get_db()
    sql = f"""
        WITH calls AS (
            SELECT
                call,
                type2 AS type,
                SUM(decision = 'CC') AS CC,
                SUM(decision = 'IC') AS IC,
                SUM(decision = 'INC') AS INC
            FROM {TABLE}
            {where}
            GROUP BY call, type2
        )
        SELECT *,
            ROUND(100.0 * CC / (CC + IC), 2) AS accuracy,
            ROUND(100.0 * CC / (CC + INC), 2) AS recognition
        FROM calls
        WHERE CC + IC + INC >= ?
        ORDER BY recognition DESC, accuracy DESC
    """
    values.append(min_sample)
    rows = conn.execute(sql, values).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/decision-breakdown")
def api_decision_breakdown():
    """Overall decision distribution."""
    params = {
        "season": request.args.get("season"),
        "playoff": request.args.get("playoff"),
        "team": request.args.get("team"),
        "call": request.args.get("call"),
    }
    where, values = _where_clause(params)

    conn = get_db()
    sql = f"""
        SELECT
            decision,
            COUNT(*) AS cnt
        FROM {TABLE}
        {where}
        {"AND" if where else "WHERE"} decision IN ('CC', 'IC', 'INC', 'CNC')
        GROUP BY decision
        ORDER BY cnt DESC
    """
    rows = conn.execute(sql, values).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/season-trends")
def api_season_trends():
    """Accuracy and recognition trends by season."""
    params = {
        "playoff": request.args.get("playoff"),
        "team": request.args.get("team"),
        "call": request.args.get("call"),
    }
    where, values = _where_clause(params)

    conn = get_db()
    sql = f"""
        SELECT
            season,
            SUM(decision = 'CC') AS CC,
            SUM(decision = 'IC') AS IC,
            SUM(decision = 'INC') AS INC,
            SUM(decision = 'CNC') AS CNC,
            ROUND(100.0 * SUM(decision = 'CC') / NULLIF(SUM(decision = 'CC') + SUM(decision = 'IC'), 0), 2) AS accuracy,
            ROUND(100.0 * SUM(decision = 'CC') / NULLIF(SUM(decision = 'CC') + SUM(decision = 'INC'), 0), 2) AS recognition,
            COUNT(*) AS total
        FROM {TABLE}
        {where}
        {"AND" if where else "WHERE"} decision IN ('CC', 'IC', 'INC', 'CNC')
            AND season IS NOT NULL AND season != ''
        GROUP BY season
        ORDER BY season
    """
    rows = conn.execute(sql, values).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/team-errors")
def api_team_errors():
    """
    Net error balance per team: how many IC+INC calls favored vs hurt them.
    Uses errorInFavor and committing_team / disadvantaged_team.
    """
    params = {
        "season": request.args.get("season"),
        "playoff": request.args.get("playoff"),
    }
    where, values = _where_clause(params)
    # WHERE clause is used in two CTEs, so we need to duplicate the values
    all_values = values + values

    conn = get_db()
    sql = f"""
        WITH team_calls AS (
            SELECT
                committing_team AS team,
                SUM(decision = 'CC') AS CC,
                SUM(decision = 'IC') AS IC_against,
                SUM(decision = 'INC') AS INC_against
            FROM {TABLE}
            {where}
            {"AND" if where else "WHERE"} committing_team IS NOT NULL AND committing_team != ''
                AND decision IN ('CC', 'IC', 'INC')
            GROUP BY committing_team
        ),
        disadvantaged_calls AS (
            SELECT
                disadvantaged_team AS team,
                SUM(decision = 'IC') AS IC_favor,
                SUM(decision = 'INC') AS INC_favor
            FROM {TABLE}
            {where}
            {"AND" if where else "WHERE"} disadvantaged_team IS NOT NULL AND disadvantaged_team != ''
                AND decision IN ('IC', 'INC')
            GROUP BY disadvantaged_team
        )
        SELECT
            t.team,
            t.CC,
            t.IC_against,
            t.INC_against,
            COALESCE(d.IC_favor, 0) AS IC_favor,
            COALESCE(d.INC_favor, 0) AS INC_favor,
            (COALESCE(d.IC_favor, 0) + COALESCE(d.INC_favor, 0))
                - (t.IC_against + t.INC_against) AS net_error_balance
        FROM team_calls t
        LEFT JOIN disadvantaged_calls d ON t.team = d.team
        WHERE t.team != ''
        ORDER BY net_error_balance DESC
    """
    rows = conn.execute(sql, all_values).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/recent-games")
def api_recent_games():
    """Most recent games with L2M summary stats."""
    limit = int(request.args.get("limit", 20))
    conn = get_db()
    sql = f"""
        SELECT
            date,
            game_details,
            gid,
            home,
            away,
            home_score,
            away_score,
            SUM(decision = 'CC') AS CC,
            SUM(decision = 'IC') AS IC,
            SUM(decision = 'INC') AS INC,
            SUM(decision = 'CNC') AS CNC,
            COUNT(*) AS total_calls
        FROM {TABLE}
        WHERE decision IN ('CC', 'IC', 'INC', 'CNC')
            AND date IS NOT NULL AND date != ''
        GROUP BY gid
        ORDER BY date DESC, gid
        LIMIT ?
    """
    rows = conn.execute(sql, [limit]).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/top-players")
def api_top_players():
    """Players most frequently involved in IC/INC calls (committing)."""
    params = {
        "season": request.args.get("season"),
        "playoff": request.args.get("playoff"),
        "team": request.args.get("team"),
    }
    where, values = _where_clause(params)
    limit = int(request.args.get("limit", 25))

    conn = get_db()
    sql = f"""
        WITH filtered AS (
            SELECT committing, committing_team, decision
            FROM {TABLE}
            {where}
            {"AND" if where else "WHERE"} committing IS NOT NULL
                AND committing NOT IN ('', 'NA')
                AND decision IN ('CC', 'IC', 'INC')
        ),
        primary_team AS (
            -- The team a player logged the most calls for, within the current
            -- filter. Selecting committing_team as a bare column alongside
            -- GROUP BY committing returned an arbitrary team for anyone who
            -- changed clubs -- which is most of this list.
            SELECT committing, committing_team FROM (
                SELECT
                    committing,
                    committing_team,
                    ROW_NUMBER() OVER (
                        PARTITION BY committing
                        ORDER BY COUNT(*) DESC, committing_team
                    ) AS rn
                FROM filtered
                WHERE committing_team IS NOT NULL
                    AND committing_team NOT IN ('', 'NA')
                GROUP BY committing, committing_team
            )
            WHERE rn = 1
        )
        SELECT
            f.committing AS player,
            p.committing_team AS team,
            SUM(f.decision = 'CC') AS CC,
            SUM(f.decision = 'IC') AS IC,
            SUM(f.decision = 'INC') AS INC,
            SUM(f.decision = 'IC') + SUM(f.decision = 'INC') AS total_errors,
            COUNT(*) AS total_calls
        FROM filtered f
        LEFT JOIN primary_team p ON p.committing = f.committing
        GROUP BY f.committing
        HAVING total_calls >= 10
        ORDER BY total_errors DESC, total_calls DESC, player
        LIMIT ?
    """
    values.append(limit)
    rows = conn.execute(sql, values).fetchall()
    return jsonify([dict(r) for r in rows])


if __name__ == "__main__":
    # Local development only. Vercel imports `app` directly, so none of this runs
    # in production -- but debug stays opt-in via L2M_DEBUG=1 regardless.
    import os
    import threading

    debug = os.environ.get("L2M_DEBUG") == "1"
    # The debug reloader installs a SIGTERM handler, which only works on the
    # main thread -- skip it when launched from a notebook/IPython console.
    in_main_thread = threading.current_thread() is threading.main_thread()
    app.run(debug=debug, port=5000, use_reloader=debug and in_main_thread)




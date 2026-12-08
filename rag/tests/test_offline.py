"""Offline unit tests: query guards, chart assembly, prompt templates, lookup query building."""


import pytest

from chicago_crime_rag import prompts
from chicago_crime_rag.charts import build_chart
from chicago_crime_rag.knowledge.lookup import direct_reference, lucene_query, rank
from chicago_crime_rag.tools.forecast import studio_crime_type
from chicago_crime_rag.tools.guards import InvalidQuery, check_cypher, check_sql, clean_sql

CTX = {"today": "2026-12-08", "data_through": "2026-11-27", "data_through_year": 2026,
       "latest_full_year": 2025, "window_start": "2021-01-01", "graph_ok": True}


# ── Cypher guard ──
@pytest.mark.parametrize("q", [
    "MATCH (c:Crime) CREATE (x:Hack) RETURN c",
    "MATCH (c:Crime) SET c.arrest = true RETURN c",
    "MATCH (c:Crime) DETACH DELETE c RETURN 1",
    "CALL dbms.components() YIELD name RETURN name",
    "CALL apoc.load.json('http://x') YIELD value RETURN value",
    "LOAD CSV FROM 'file:///x' AS r RETURN r",
    "MATCH (c) RETURN c; MATCH (d) DELETE d",
    "MATCH (c:Crime) WITH c CALL { WITH c DELETE c } IN TRANSACTIONS RETURN 1",
    "MATCH (c:Crime)",  # no RETURN
])
def test_cypher_guard_rejects(q):
    with pytest.raises(InvalidQuery):
        check_cypher(q, 1000)


def test_cypher_guard_allows_and_limits():
    q = check_cypher("```cypher\nMATCH (c:Crime) WHERE c.description = 'Create Set' RETURN count(c) AS n;\n```", 1000)
    assert q.endswith("LIMIT 1000") and "```" not in q
    q2 = check_cypher("CALL db.index.vector.queryNodes('x', 3, $v) YIELD node RETURN node.id LIMIT 3", 1000)
    assert q2.count("LIMIT") == 1
    assert check_cypher("MATCH (c:Crime) CALL { WITH c RETURN c.year AS y } RETURN y LIMIT 5", 10)


# ── SQL guard ──
@pytest.mark.parametrize("q", [
    "DELETE FROM crime_incidents", "UPDATE x SET a = 1", "DROP TABLE x",
    "SELECT 1; SELECT 2", "CREATE TABLE x (a int)", "SELECT * INTO newtab FROM crime_incidents",
    "COPY crime_incidents TO '/tmp/x'",
])
def test_sql_guard_rejects(q):
    with pytest.raises(InvalidQuery):
        check_sql(q)


def test_sql_guard_allows():
    assert check_sql('WITH t AS (SELECT "YEAR" FROM "crime_incidents") SELECT count(*) FROM t;')
    assert clean_sql("```sql\nSELECT 1\n```") == "SELECT 1"
    assert clean_sql("INVALID_REQUEST") is None


# ── charts ──
ROWS = [{"month": m, "thefts": 100 + m} for m in range(1, 13)]


def test_chart_built_from_real_columns():
    spec = build_chart({"mark": "line", "x": "month", "y": "thefts", "title": "t"}, ["month", "thefts"], ROWS)
    assert spec["data"]["values"] == ROWS and spec["encoding"]["x"]["type"] == "ordinal"


@pytest.mark.parametrize("enc", [
    {"mark": "line", "x": "month", "y": "invented"},  # unknown column
    {"mark": "pie", "x": "month", "y": "thefts"},  # unknown mark
    None,
])
def test_chart_dropped_when_invalid(enc):
    assert build_chart(enc, ["month", "thefts"], ROWS) is None


def test_no_chart_for_single_value():
    assert build_chart({"mark": "bar", "x": "a", "y": "n"}, ["a", "n"], [{"a": "x", "n": 1}]) is None


# ── prompts render (double-escaped braces) ──
def test_prompts_render():
    plan = prompts.PLAN_SYSTEM.format(**CTX)
    assert "2026-11-27" in plan and "{" not in plan.replace("{}", "")
    schema = prompts.GRAPH_SCHEMA.format(**CTX)
    assert "(:Crime {id, case_number" in schema and "2021-01-01" in schema
    cy = prompts.CYPHER_SYSTEM.format(schema=schema)
    assert "(:Ward {id: 28})" in cy
    ans = prompts.ANSWER_SYSTEM.format(data_through="2026-11-27", wants_chart="auto")
    meta = ans.split(prompts.META_MARKER + " followed by ONE line of JSON:\n")[1]
    assert meta.startswith('{"chart": null or {"mark"') and "{{" not in ans
    assert prompts.SQL_SYSTEM_PROMPT.startswith("You are a PostgreSQL expert.")


# ── lookup / forecast helpers ──
def test_lookup_helpers():
    assert lucene_query("wicker prk") == '"wicker prk"^4 OR (wicker~1 AND prk~1)'
    assert direct_reference("Ward 28")[2] == {"id": 28}
    assert direct_reference("police district 11")[0] == "District"
    rows = [{"label": "Ward", "id": 44, "name": "Lake View / Wrigleyville", "score": 8.9},
            {"label": "CommunityArea", "id": 6, "name": "Lake View", "score": 5.1}]
    assert rank(rows)["primary"]["profile_id"] == "community_area:6"
    assert studio_crime_type("Motor Vehicle Theft") == "MOTOR VEHICLE THEFT"
    assert studio_crime_type("Violent") == "violent_count"


# ── exact summary (the LLM once summed a 12-month series to 735 instead of 638) ──
def test_summary_is_exact():
    from chicago_crime_rag.agent import summarize
    counts = [45, 39, 38, 59, 66, 73, 62, 59, 48, 54, 56, 39]
    rows = [{"month": i + 1, "homicides": n} for i, n in enumerate(counts)]
    s = summarize(["month", "homicides"], rows)
    assert s["homicides"]["total"] == 638 and s["homicides"]["max"] == 73
    assert s["homicides"]["max_at"] == 6 and s["homicides"]["min_at"] == 3
    gappy = [r for r in rows if r["month"] != 9]
    assert summarize(["month", "homicides"], gappy)["months_with_zero"] == [9]
    named = [{"area": "Austin", "n": 353}, {"area": "Loop", "n": 229}]
    assert summarize(["area", "n"], named)["n"]["max_at"] == "Austin"


def test_summary_average_counts_zero_months():
    from chicago_crime_rag.agent import summarize
    rows = [{"month": m, "homicides": 4} for m in range(1, 13) if m != 9]  # 11 rows, total 44
    s = summarize(["month", "homicides"], rows)
    assert s["homicides"]["average"] == round(44 / 12, 2)
    assert s["homicides"]["min"] == 0 and s["homicides"]["min_at"] == [9]


def test_month_axis_names_and_safe_types():
    spec = build_chart({"mark": "line", "x": "month", "y": "thefts"}, ["month", "thefts"], ROWS)
    assert spec["encoding"]["x"]["axis"]["labelAngle"] == 0 and "Jan" in spec["encoding"]["x"]["axis"]["labelExpr"]
    # month given as temporal must not crash
    assert build_chart({"mark": "line", "x": "month", "y": "thefts", "x_type": "temporal"},
                       ["month", "thefts"], ROWS) is not None

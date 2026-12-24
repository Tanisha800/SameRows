"""Gets query plans from Postgres and points out their most expensive steps."""

from dataclasses import dataclass
from typing import Any

import psycopg

Plan = dict[str, Any]


@dataclass(frozen=True)
class PlanStep:
    description: str
    own_cost: float  # without the steps below it
    estimated_rows: int


def get_plan(connection: psycopg.Connection, query_sql: str) -> Plan:
    """Plan the query without running it. VERBOSE also returns Postgres's query id."""
    try:
        # prepare=True accepts one statement only, so nothing can hide behind a semicolon.
        row = connection.execute(
            f"EXPLAIN (VERBOSE, SETTINGS, FORMAT JSON) {query_sql}", prepare=True
        ).fetchone()
        assert row is not None
        return row[0][0]
    finally:
        connection.rollback()


def get_fingerprint(plan: Plan) -> int:
    return plan["Query Identifier"]


def get_total_cost(plan: Plan) -> float:
    return plan["Plan"]["Total Cost"]


def find_expensive_steps(plan: Plan, count: int) -> list[PlanStep]:
    steps = [describe_step(node) for node in list_nodes(plan["Plan"])]
    return sorted(steps, key=lambda step: step.own_cost, reverse=True)[:count]


def list_nodes(node: Plan) -> list[Plan]:
    nodes = [node]
    for child in node.get("Plans", []):
        nodes.extend(list_nodes(child))
    return nodes


def describe_step(node: Plan) -> PlanStep:
    # Postgres reports cost including the steps below, so subtract them. This is approximate:
    # a step under a loop runs many times, but its cost is reported for a single run.
    children_cost = sum(child["Total Cost"] for child in node.get("Plans", []))
    table = f" on {node['Relation Name']}" if "Relation Name" in node else ""
    return PlanStep(
        description=node["Node Type"] + table,
        own_cost=max(0.0, node["Total Cost"] - children_cost),
        estimated_rows=node["Plan Rows"],
    )

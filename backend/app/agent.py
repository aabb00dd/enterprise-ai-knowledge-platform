import re
from dataclasses import asdict
from decimal import Decimal
from difflib import unified_diff
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import Principal
from .db import Page
from .equipment import equipment_summary, load_equipment, load_maintenance, maintenance_summary
from .retrieval import EQUIPMENT_PATTERN, Hit, document_for, retrieve
from .schemas import ComparisonInput, EquipmentCode, Input, SearchInput
from .telemetry import observe


class EquipmentToolInput(Input):
    code: EquipmentCode


class CalculationInput(Input):
    operation: Literal["add", "subtract", "multiply", "divide"]
    left: Decimal = Field(ge=-1_000_000_000, le=1_000_000_000, max_digits=16)
    right: Decimal = Field(ge=-1_000_000_000, le=1_000_000_000, max_digits=16)


def calculate(args: CalculationInput) -> Decimal:
    if args.operation == "add":
        return args.left + args.right
    if args.operation == "subtract":
        return args.left - args.right
    if args.operation == "multiply":
        return args.left * args.right
    if args.right == 0:
        raise ValueError("Cannot divide by zero")
    return args.left / args.right


def lookup_equipment(db: Session, principal: Principal, request: EquipmentToolInput) -> dict | None:
    if record := load_equipment(db, principal, request.code):
        return equipment_summary(record)
    return None


def lookup_maintenance(db: Session, principal: Principal, request: EquipmentToolInput) -> list[dict]:
    return [maintenance_summary(record) for record in load_maintenance(db, principal, request.code)[:10]]


def compare_versions(db: Session, principal: Principal, request: ComparisonInput) -> dict:
    first = document_for(db, principal, request.first)
    second = document_for(db, principal, request.second)
    if not first or not second or first.status != "ready" or second.status != "ready":
        raise LookupError("One or both document versions are unavailable")
    if first.title_key != second.title_key:
        raise ValueError("Select two versions of the same document")

    def get_lines(doc_id: str) -> list[str]:
        rows = db.scalars(select(Page).where(Page.document_id == doc_id).order_by(Page.number).limit(50))
        return [line for row in rows for line in [f"[page {row.number}]", *row.text[:2000].splitlines()]]

    changes = list(
        unified_diff(get_lines(first.id), get_lines(second.id), first.version, second.version, n=2)
    )
    return {
        "title": first.title,
        "first_version": first.version,
        "second_version": second.version,
        "changes": changes[:100],
        "truncated": len(changes) > 100,
    }


class AgentState(TypedDict, total=False):
    query: str
    limit: int
    include_archived: bool
    code: str | None
    hits: list[Hit]
    retrieval_ms: float
    tools: list[str]
    equipment: dict | None
    maintenance: list[dict]
    comparison: dict | None
    compared_document_ids: list[str]
    report: dict | None


VERSION_PAIR = re.compile(r"\b([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})\b")


def run_agent(
    db: Session,
    principal: Principal,
    query: str,
    limit: int = 5,
    include_archived: bool = False,
    code: str | None = None,
) -> AgentState:
    def identify(state: AgentState) -> AgentState:
        codes = set(item.upper() for item in EQUIPMENT_PATTERN.findall(state["query"]))
        return {"code": code or (next(iter(codes)) if len(codes) == 1 else None)}

    def find_documents(state: AgentState) -> AgentState:
        args = SearchInput(
            query=state["query"],
            strategy="agent",
            limit=state["limit"],
            include_archived=state["include_archived"],
            equipment_code=state.get("code"),
        )
        with observe("document_search", "tool") as span:
            hits, latency = retrieve(db, principal, args)
            if span:
                span.update(output={"result_count": len(hits), "retrieval_ms": latency})
        return {"hits": hits, "retrieval_ms": latency, "tools": ["document_search"]}

    def enrich(state: AgentState) -> AgentState:
        validated = EquipmentToolInput(code=state["code"]) if state.get("code") else None
        tools = state["tools"].copy()
        equipment = None
        maintenance = []
        comparison = None
        if validated:
            with observe("equipment_lookup", "tool"):
                equipment = lookup_equipment(db, principal, validated)
            tools.append("equipment_lookup")
            if re.search(r"mainten|servic|underhåll", state["query"], re.IGNORECASE):
                with observe("maintenance_history", "tool"):
                    maintenance = lookup_maintenance(db, principal, validated)
                tools.append("maintenance_history")
        ids = VERSION_PAIR.findall(state["query"])
        if len(ids) == 2 and re.search(r"compar|jämför", state["query"], re.IGNORECASE):
            tools.append("document_comparison")
            try:
                with observe("document_comparison", "tool"):
                    comparison = compare_versions(db, principal, ComparisonInput(first=ids[0], second=ids[1]))
            except (LookupError, ValueError):
                comparison = {"status": "unavailable"}
        report = None
        if re.search(r"\b(report|rapport)\b", state["query"], re.IGNORECASE):
            with observe("structured_report", "tool"):
                report = {
                    "equipment": equipment,
                    "maintenance": maintenance,
                    "documents": [asdict(hit) for hit in state["hits"]],
                }
            tools.append("structured_report")
        return {
            "equipment": equipment,
            "maintenance": maintenance,
            "comparison": comparison,
            "compared_document_ids": ids if comparison and "changes" in comparison else [],
            "report": report,
            "tools": tools,
        }

    graph = StateGraph(AgentState)
    graph.add_node("identify_equipment", identify)
    graph.add_node("retrieve_authorised_documents", find_documents)
    graph.add_node("run_read_only_tools", enrich)
    graph.add_edge(START, "identify_equipment")
    graph.add_edge("identify_equipment", "retrieve_authorised_documents")
    graph.add_edge("retrieve_authorised_documents", "run_read_only_tools")
    graph.add_edge("run_read_only_tools", END)
    return graph.compile().invoke(
        {"query": query, "limit": limit, "include_archived": include_archived}, config={"recursion_limit": 6}
    )

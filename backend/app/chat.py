import json
import logging
from time import perf_counter

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .agent import compare_versions, run_agent
from .answering import PROMPT_VERSION, answer, reconcile_maintenance
from .auth import Principal, actor, audit, bind_principal, redis, resolve_session
from .config import settings
from .db import Conversation, Document, Feedback, Message, SessionLocal, session
from .generation import synthesize
from .retrieval import retrieve, visible_documents
from .schemas import ChatInput, ComparisonInput, FeedbackInput, SearchInput
from .telemetry import observe, score

logger = logging.getLogger(__name__)
router = APIRouter(tags=["assistant"])


def conversation_for(db: Session, principal: Principal, conversation_id: str) -> Conversation | None:
    return db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.tenant == principal.tenant,
            Conversation.subject == principal.subject,
        )
    )


def conversation_summary(conversation: Conversation) -> dict:
    return {"id": conversation.id, "title": conversation.title, "created_at": conversation.created_at}


@router.get("/conversations")
def conversations(principal: Principal = Depends(actor), db: Session = Depends(session)):
    rows = db.scalars(
        select(Conversation)
        .where(Conversation.tenant == principal.tenant, Conversation.subject == principal.subject)
        .order_by(Conversation.created_at.desc(), Conversation.id)
        .limit(100)
    )
    return [conversation_summary(row) for row in rows]


@router.get("/conversations/{conversation_id}")
def conversation(conversation_id: str, principal: Principal = Depends(actor), db: Session = Depends(session)):
    row = conversation_for(db, principal, conversation_id)
    if row is None:
        raise HTTPException(404, "Conversation not found")
    messages = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == row.id)
            .order_by(Message.created_at, Message.id)
            .limit(500)
        )
    )
    cited = {citation["document_id"] for msg in messages for citation in msg.citations}
    visible = (
        set(
            db.scalars(
                visible_documents(principal).where(Document.id.in_(cited)).with_only_columns(Document.id)
            )
        )
        if cited
        else set()
    )
    return {
        **conversation_summary(row),
        "messages": [
            {
                "id": msg.id,
                "role": msg.role,
                "created_at": msg.created_at,
                "content": msg.content
                if all(citation["document_id"] in visible for citation in msg.citations)
                else "This answer's sources are no longer available.",
                "citations": msg.citations
                if all(citation["document_id"] in visible for citation in msg.citations)
                else [],
                "status": msg.status,
                "answer_mode": msg.answer_mode,
                "generation_status": msg.generation_status,
            }
            for msg in messages
        ],
    }


def event(kind: str, **fields) -> str:
    return json.dumps({"type": kind, **fields}, ensure_ascii=False, default=str) + "\n"


def enforce_release_scope(
    db: Session, session_id: str | None, principal: Principal, current_ids: set[str], comparison_ids: set[str]
) -> None:
    current = resolve_session(session_id, db)
    if current is None or (current.subject, current.tenant, current.role) != (
        principal.subject,
        principal.tenant,
        principal.role,
    ):
        raise PermissionError("Session authority changed")
    bind_principal(db, principal)
    required = current_ids | comparison_ids
    if not required:
        return
    rows = db.execute(
        visible_documents(current)
        .where(
            Document.id.in_(required),
            Document.status == "ready",
        )
        .with_only_columns(Document.id, Document.current)
    )
    authorized = {doc_id for doc_id, active in rows if active or doc_id not in current_ids}
    if authorized != required:
        raise PermissionError("Document authority changed")


@router.post("/chat")
def chat(
    body: ChatInput,
    request: Request,
    principal: Principal = Depends(actor),
    db: Session = Depends(session),
):
    if body.conversation_id:
        conversation = conversation_for(db, principal, body.conversation_id)
        if conversation is None:
            raise HTTPException(404, "Conversation not found")
    else:
        conversation = Conversation(
            tenant=principal.tenant, subject=principal.subject, title=body.question[:100]
        )
        db.add(conversation)
        db.flush()
    conversation_id = conversation.id
    db.add(Message(conversation_id=conversation_id, role="user", content=body.question))
    db.commit()
    session_id = request.session.get("sid")
    mode = body.answer_mode or ("extractive" if settings().generation_mode == "extractive" else "generative")

    def stream():
        yield event("meta", conversation_id=conversation_id)
        started = perf_counter()
        trace_id = None
        try:
            with observe(
                "assistant.query",
                metadata={
                    "strategy": body.strategy,
                    "prompt_version": PROMPT_VERSION,
                    "mode": mode,
                },
            ) as workflow:
                with SessionLocal() as store:
                    bind_principal(store, principal)
                    tools = []
                    agent_result = {}
                    with observe("retrieval", "retriever") as span:
                        if body.strategy == "agent":
                            agent_result = run_agent(store, principal, body.question, limit=8)
                            hits, retrieval_ms = agent_result["hits"], agent_result["retrieval_ms"]
                            tools = agent_result["tools"]
                        else:
                            hits, retrieval_ms = retrieve(
                                store,
                                principal,
                                SearchInput(query=body.question, strategy=body.strategy, limit=8),
                            )
                        if span:
                            span.update(output={"result_count": len(hits), "retrieval_ms": retrieval_ms})
                    with observe("answer.validate", metadata={"prompt_version": PROMPT_VERSION}):
                        result = answer(store, body.question, hits, body.language)
                        result = reconcile_maintenance(
                            body.question,
                            result,
                            agent_result.get("maintenance", []),
                            body.language,
                        )
                    report = agent_result.get("report")
                    current_ids = {citation["document_id"] for citation in result.citations}
                    if report:
                        current_ids.update(item["document_id"] for item in report["documents"])
                    compare_ids = set(agent_result.get("compared_document_ids", []))
                if mode == "generative":
                    with SessionLocal() as store:
                        enforce_release_scope(store, session_id, principal, current_ids, compare_ids)
                synthesis = synthesize(result, body.question, body.language, principal.tenant, mode)
                result = synthesis.answer
                if synthesis.answer_mode == "generative":
                    result = reconcile_maintenance(
                        body.question, result, agent_result.get("maintenance", []), body.language
                    )
                if result.calculation:
                    tools.append("calculator")
                with SessionLocal.begin() as store:
                    enforce_release_scope(store, session_id, principal, current_ids, compare_ids)
                    message = Message(
                        conversation_id=conversation_id,
                        role="assistant",
                        content=result.text,
                        citations=result.citations,
                        status=result.status,
                        answer_mode=synthesis.answer_mode,
                        generation_status=synthesis.status,
                    )
                    store.add(message)
                    audit(store, principal, f"assistant.{result.status}", conversation_id)
                    store.flush()
                    message_id = message.id
                if workflow:
                    trace_id = workflow.trace_id
                    workflow.update(
                        output={
                            "status": result.status,
                            "citation_count": len(result.citations),
                            "tool_count": len(tools),
                            "retrieval_ms": retrieval_ms,
                            "answer_mode": synthesis.answer_mode,
                            "generation_status": synthesis.status,
                        }
                    )
        except PermissionError:
            yield event("error", detail="The session or source access changed. Sign in or ask again.")
            return
        except Exception as exc:
            logger.error("assistant_error strategy=%s type=%s", body.strategy, type(exc).__name__)
            yield event("error", detail="The assistant could not complete this request. Try again.")
            return
        if trace_id:
            try:
                redis.set(f"trace:{message_id}", trace_id, ex=86400 * 30)
            except Exception:
                logger.warning("trace_reference_unavailable message_id=%s", message_id)
        for offset in range(0, len(result.text), 36):
            yield event("delta", text=result.text[offset : offset + 36])
        yield event(
            "done",
            message_id=message_id,
            conversation_id=conversation_id,
            citations=result.citations,
            status=result.status,
            tools=tools,
            retrieval_ms=round(retrieval_ms, 3),
            latency_ms=round((perf_counter() - started) * 1000, 3),
            usage=result.usage,
            answer_mode=synthesis.answer_mode,
            requested_answer_mode=mode,
            generation_status=synthesis.status,
            generation_cache_hit=synthesis.cache_hit,
            report=agent_result.get("report"),
            comparison=agent_result.get("comparison"),
        )

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


@router.post("/feedback", status_code=204)
def feedback(body: FeedbackInput, principal: Principal = Depends(actor), db: Session = Depends(session)):
    message = db.get(Message, body.message_id)
    if (
        not message
        or message.role != "assistant"
        or not conversation_for(db, principal, message.conversation_id)
    ):
        raise HTTPException(404, "Message not found")
    row = insert(Feedback).values(
        tenant=principal.tenant,
        subject=principal.subject,
        message_id=message.id,
        rating=body.rating,
        comment=body.comment,
    )
    db.execute(
        row.on_conflict_do_update(
            index_elements=["message_id", "subject"],
            set_={"rating": row.excluded.rating, "comment": row.excluded.comment},
        )
    )
    audit(db, principal, "assistant.feedback", message.id)
    db.commit()
    try:
        score(redis.get(f"trace:{message.id}"), "user-feedback", float(body.rating))
    except RedisError:
        logger.warning("feedback_telemetry_unavailable message_id=%s", message.id)
    return Response(status_code=204)


@router.post("/documents/compare")
def compare(body: ComparisonInput, principal: Principal = Depends(actor), db: Session = Depends(session)):
    try:
        return compare_versions(db, principal, body)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

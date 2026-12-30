import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from app.db import (
    Chunk,
    Conversation,
    Document,
    Membership,
    SessionLocal,
    User,
    Workspace,
    scope_request,
    uuid,
)
from sqlalchemy import delete, insert, select, text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.integration


def test_postgresql_roles_apply_scope_to_unfiltered_queries_and_pooled_connections():
    if not os.environ.get("API_BASE_URL"):
        pytest.skip("Set API_BASE_URL to run tests against live dependencies")
    tenants = [f"rls-{uuid()}" for _ in range(2)]
    subjects = [f"user-{uuid()}" for _ in range(2)]
    documents = [uuid() for _ in range(3)]
    chunks = [uuid() for _ in range(3)]
    dialogs = [uuid() for _ in range(2)]
    assignments = [0, 0, 1]
    with SessionLocal.begin() as store:
        store.execute(insert(Workspace), [{"id": tenant, "name": tenant} for tenant in tenants])
        store.execute(insert(User), [{"subject": subject, "name": subject} for subject in subjects])
        store.execute(
            insert(Membership),
            [
                {"tenant": tenant, "subject": subject, "role": "employee"}
                for tenant, subject in zip(tenants, subjects, strict=True)
            ],
        )
        store.execute(
            insert(Document),
            [
                {
                    "id": doc,
                    "tenant": tenants[assignments[i]],
                    "title": doc,
                    "title_key": doc,
                    "version": "1",
                    "sha256": doc,
                    "object_key": doc,
                    "visibility": "admin" if i == 1 else "workspace",
                }
                for i, doc in enumerate(documents)
            ],
        )
        store.execute(
            insert(Chunk),
            [
                {"id": chunk, "document_id": doc, "page": 1, "text": "test data"}
                for chunk, doc in zip(chunks, documents, strict=True)
            ],
        )
        store.execute(
            insert(Conversation),
            [
                {"id": dialogs[i], "tenant": tenants[0], "subject": subjects[i], "title": "RLS test"}
                for i in range(2)
            ],
        )
        owner = store.scalar(text("SELECT current_user"))

    def scoped_reads(index):
        tenant_idx = index % 2
        expected = 0 if tenant_idx == 0 else 2
        with SessionLocal() as store:
            scope_request(store, tenant=tenants[tenant_idx], subject=subjects[tenant_idx], role="employee")
            assert store.scalar(text("SELECT current_user")) == "fieldwork_request"
            for _ in range(2):
                assert list(store.scalars(select(Document.id))) == [documents[expected]]
                assert list(store.scalars(select(Chunk.id))) == [chunks[expected]]
                assert list(store.scalars(select(Conversation.id))) == (
                    dialogs[:1] if tenant_idx == 0 else []
                )
                store.commit()
            with pytest.raises(DBAPIError):
                store.execute(
                    insert(Conversation).values(
                        tenant=tenants[1 - tenant_idx], subject=subjects[tenant_idx], title="Wrong tenant"
                    )
                )

    try:
        with ThreadPoolExecutor(max_workers=4) as executor:
            list(executor.map(scoped_reads, range(16)))
        with SessionLocal() as store:
            assert store.scalar(text("SELECT current_user")) == owner
            assert len(list(store.scalars(select(Document.id).where(Document.id.in_(documents))))) == 3
    finally:
        with SessionLocal.begin() as store:
            store.execute(delete(Conversation).where(Conversation.id.in_(dialogs)))
            store.execute(delete(Document).where(Document.id.in_(documents)))
            store.execute(delete(Membership).where(Membership.tenant.in_(tenants)))
            store.execute(delete(User).where(User.subject.in_(subjects)))
            store.execute(delete(Workspace).where(Workspace.id.in_(tenants)))

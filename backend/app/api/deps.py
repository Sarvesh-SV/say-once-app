from __future__ import annotations

from dataclasses import dataclass
import sqlite3
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

from app.auth import SessionUser, decode_access_token
from app.config import Settings
from app.db.repository import KiranaRepository
from app.embeddings.base import EmbeddingProvider
from app.graph.billing_graph import BillingGraphService
from app.llm.base import LLMClient
from app.manage.agent import ManageAgentService
from app.nlp.resolver import ItemResolver
from app.providers import create_embedding_provider, create_llm_client


_bearer = HTTPBearer(auto_error=False)


@dataclass
class AppContainer:
    settings: Settings
    repo: KiranaRepository
    llm: LLMClient
    embeddings: EmbeddingProvider
    resolver: ItemResolver
    manage_agent: ManageAgentService
    billing_graph: BillingGraphService
    checkpoint_conn: sqlite3.Connection

    def close(self) -> None:
        self.repo.close()
        self.checkpoint_conn.close()


def build_container(settings: Settings) -> AppContainer:
    db_path = (
        ":memory:"
        if settings.database_path == ":memory:"
        else str(settings.resolved_database_path)
    )
    repo = KiranaRepository(db_path)
    llm = create_llm_client(settings)
    embeddings = create_embedding_provider(settings)
    resolver = ItemResolver(embeddings, repo=repo)
    manage_agent = ManageAgentService(repo=repo, llm=llm)
    checkpoint_conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10.0)
    checkpoint_conn.execute("PRAGMA journal_mode=WAL")
    checkpoint_conn.execute("PRAGMA busy_timeout=10000")
    billing_graph = BillingGraphService(
        repo=repo,
        llm=llm,
        resolver=resolver,
        checkpoint_conn=checkpoint_conn,
    )

    def _run_manage(shop_id: int, user_id: int, req: str, lang: str):
        # Fetch role from users table? Better: store role in SessionUser or lookup user row
        users = repo.list_users(shop_id)
        role = next((u.role for u in users if u.id == user_id), "staff")
        return manage_agent.run(
            shop_id=shop_id,
            user_id=user_id,
            role=role,
            request_text=req,
            language=lang,
        )

    billing_graph.set_manage_runner(_run_manage)
    return AppContainer(
        settings=settings,
        repo=repo,
        llm=llm,
        embeddings=embeddings,
        resolver=resolver,
        manage_agent=manage_agent,
        billing_graph=billing_graph,
        checkpoint_conn=checkpoint_conn,
    )


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> SessionUser:
    if not creds or not creds.credentials:
        raise HTTPException(status_code=401, detail="Missing authentication token")
    container = get_container(request)
    try:
        return decode_access_token(creds.credentials, container.settings)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from exc


def require_owner(user: SessionUser = Depends(get_current_user)) -> SessionUser:
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="Owner permission required")
    return user

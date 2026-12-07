from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles
from psycopg.rows import DictRow
from starlette.concurrency import run_in_threadpool

from .ai_service import DRAFT_FALLBACK, DraftModelUnavailableError, InvalidDraftError, draft_ticket, langfuse_client
from .app.config import PROJECT_ROOT, Settings
from .app.llm import ProviderResponseError, generate_reply
from .auth import CurrentUser, OptionalUser, SupabaseAuth, require_user
from .database import (
    DBConnection,
    Database,
    create_record,
    database_pool,
    database_status,
    delete_record,
    list_records,
    read_record,
    reserve_draft_request,
    update_record,
)
from .schema import (
    Comment,
    CommentCreate,
    CommentUpdate,
    GenerateRequest,
    GenerateResponse,
    HealthResponse,
    Project,
    ProjectCreate,
    ProjectUpdate,
    SubtaskCreate,
    SubtaskUpdate,
    Text,
    Ticket,
    TicketCreate,
    TicketCreated,
    TicketDraft,
    TicketDraftRequest,
    TicketPage,
    TicketUpdate,
)
from .session import router as session_router
from .request_logging import RequestLoggingMiddleware

api = APIRouter(prefix="/api")
tickets_api = APIRouter(dependencies=[Depends(require_user)])


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings()
    app.state.settings = settings
    app.state.supabase_auth = (
        SupabaseAuth(settings.supabase_url, settings.supabase_jwt_secret)
        if settings.supabase_url is not None
        else None
    )
    async with (
        database_pool(settings.database_url) as pool,
        httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client,
        httpx.AsyncClient(timeout=8) as auth_client,
        langfuse_client(settings) as tracer,
    ):
        app.state.database = pool
        app.state.llm_client = client
        app.state.auth_client = auth_client
        app.state.langfuse = tracer
        yield


@api.get("/health", tags=["System"])
def health(request: Request) -> HealthResponse:
    return HealthResponse(
        llm_configured=request.app.state.settings.llm_configured,
        database=database_status(request.app.state.database),
    )


@api.post("/generate", tags=["Model"])
async def generate(body: GenerateRequest, request: Request) -> GenerateResponse:
    settings = request.app.state.settings
    if not settings.llm_configured:
        raise HTTPException(503, "Set LLM_BASE_URL and LLM_MODEL in the backend environment.")

    try:
        text = await generate_reply(request.app.state.llm_client, settings, body.prompt)
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "The model provider timed out. Try again.") from exc
    except (httpx.HTTPError, ProviderResponseError) as exc:
        raise HTTPException(502, "The model provider could not return a reply.") from exc
    return GenerateResponse(text=text)


@api.post("/ai/draft-ticket", tags=["AI"])
async def generate_ticket_draft(body: TicketDraftRequest, request: Request, user: CurrentUser) -> TicketDraft:
    settings: Settings = request.app.state.settings
    if settings.groq_api_key is None:
        raise HTTPException(503, DRAFT_FALLBACK)
    try:
        await run_in_threadpool(reserve_draft_request, request, user.user_id)
    except HTTPException as exc:
        if exc.status_code == 429:
            raise
        raise HTTPException(503, DRAFT_FALLBACK) from exc
    try:
        return await draft_ticket(
            request.app.state.llm_client, settings.groq_api_key, settings.groq_model, body.note,
            tracer=request.app.state.langfuse, request_id=request.state.request_id,
        )
    except DraftModelUnavailableError as exc:
        raise HTTPException(503, DRAFT_FALLBACK) from exc
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise HTTPException(504, DRAFT_FALLBACK) from exc
    except (InvalidDraftError, httpx.HTTPError) as exc:
        raise HTTPException(502, DRAFT_FALLBACK) from exc


@api.get("/projects", response_model=list[Project], tags=["Projects"])
def list_projects(db: Database) -> list[DictRow]:
    return list_records(db, "projects")


@api.post("/projects", response_model=Project, status_code=201, tags=["Projects"])
def create_project(body: ProjectCreate, user: OptionalUser, db: Database) -> DictRow:
    data = body.model_dump()
    if user is not None:
        db.execute("INSERT INTO public.users (id) VALUES (%s) ON CONFLICT (id) DO NOTHING", (user.user_id,))
        data["created_by"] = user.user_id
    return create_record(db, "projects", data)


@api.get("/projects/{project_id}", response_model=Project, tags=["Projects"])
def get_project(project_id: UUID, db: Database) -> DictRow:
    return read_record(db, "projects", project_id)


@api.patch("/projects/{project_id}", response_model=Project, tags=["Projects"])
def update_project(project_id: UUID, body: ProjectUpdate, db: Database) -> DictRow:
    return update_record(db, "projects", project_id, body.model_dump(exclude_unset=True))


@api.delete("/projects/{project_id}", status_code=204, tags=["Projects"])
def delete_project(project_id: UUID, user: CurrentUser, db: Database) -> None:
    if user.role == "admin":
        delete_record(db, "projects", project_id)
        return

    project = read_record(db, "projects", project_id)
    if project["created_by"] != user.user_id:
        raise HTTPException(403, "Only a project owner or admin can delete the project.")
    delete_record(db, "projects", project_id, created_by=user.user_id)


def ticket_write_database(db: Database) -> DBConnection:
    # Concurrent hierarchy edits must validate against a consistent snapshot.
    db.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
    return db


TicketWriteDatabase = Annotated[DBConnection, Depends(ticket_write_database)]


def validate_parent(
    db: DBConnection, project_id: UUID, parent_id: UUID, ticket_id: UUID | None = None
) -> None:
    parent = read_record(db, "tickets", parent_id)
    if parent["project_id"] != project_id:
        raise HTTPException(409, "A subtask must be in the same project as its parent.")
    if ticket_id is None:
        return

    cycle = db.execute(
        """
        WITH RECURSIVE ancestors AS (
            SELECT id, parent_id FROM public.tickets WHERE id = %s
            UNION
            SELECT ticket.id, ticket.parent_id FROM public.tickets AS ticket
            JOIN ancestors ON ticket.id = ancestors.parent_id
        )
        SELECT id FROM ancestors WHERE id = %s
        """,
        (parent_id, ticket_id),
    ).fetchone()
    if cycle is not None:
        raise HTTPException(409, "This parent would create a cycle in the ticket hierarchy.")


@tickets_api.get("/tickets", response_model=TicketPage, tags=["Tickets"])
def list_tickets(
    db: Database,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    project_id: UUID | None = None,
    status: Text | None = None,
    parent_id: UUID | None = None,
) -> dict:
    filters = {
        key: value
        for key, value in {"project_id": project_id, "status": status, "parent_id": parent_id}.items()
        if value is not None
    }
    rows = list_records(db, "tickets", limit=limit + 1, offset=offset, **filters)
    return {
        "items": rows[:limit],
        "limit": limit,
        "offset": offset,
        "has_more": len(rows) > limit,
    }


@tickets_api.post("/tickets", response_model=TicketCreated, status_code=201, tags=["Tickets"])
def create_ticket(body: TicketCreate, db: TicketWriteDatabase) -> DictRow:
    read_record(db, "projects", body.project_id)
    if body.parent_id is not None:
        validate_parent(db, body.project_id, body.parent_id)
    ticket = create_record(db, "tickets", body.model_dump(exclude={"subtasks"}))
    subtasks = [
        create_record(db, "tickets", {"title": title, "project_id": body.project_id, "parent_id": ticket["id"]})
        for title in body.subtasks
    ]
    return {**ticket, "subtasks": subtasks}


@tickets_api.get("/tickets/{ticket_id}", response_model=Ticket, tags=["Tickets"])
def get_ticket(ticket_id: UUID, db: Database) -> DictRow:
    return read_record(db, "tickets", ticket_id)


@tickets_api.patch("/tickets/{ticket_id}", response_model=Ticket, tags=["Tickets"])
def update_ticket(ticket_id: UUID, body: TicketUpdate, db: TicketWriteDatabase) -> DictRow:
    changes = body.model_dump(exclude_unset=True)
    if "parent_id" in changes or "project_id" in changes:
        current = read_record(db, "tickets", ticket_id)
        project = changes.get("project_id", current["project_id"])
        parent = changes.get("parent_id", current["parent_id"])
        if project != current["project_id"]:
            read_record(db, "projects", project)
            child = db.execute(
                "SELECT id FROM public.tickets WHERE parent_id = %s AND project_id <> %s LIMIT 1",
                (ticket_id, project),
            ).fetchone()
            if child is not None:
                raise HTTPException(
                    409, "Move or detach the subtasks before changing this ticket's project."
                )
        if parent is not None:
            validate_parent(db, project, parent, ticket_id)

    return update_record(db, "tickets", ticket_id, changes)


@tickets_api.delete("/tickets/{ticket_id}", status_code=204, tags=["Tickets"])
def delete_ticket(ticket_id: UUID, db: Database) -> None:
    delete_record(db, "tickets", ticket_id)


@tickets_api.get("/tickets/{parent_id}/subtasks", response_model=list[Ticket], tags=["Subtasks"])
def list_subtasks(parent_id: UUID, db: Database) -> list[DictRow]:
    read_record(db, "tickets", parent_id)
    return list_records(db, "tickets", parent_id=parent_id)


@tickets_api.post("/tickets/{parent_id}/subtasks", response_model=Ticket, status_code=201, tags=["Subtasks"])
def create_subtask(parent_id: UUID, body: SubtaskCreate, db: TicketWriteDatabase) -> DictRow:
    parent = read_record(db, "tickets", parent_id)
    data = {**body.model_dump(), "project_id": parent["project_id"], "parent_id": parent_id}
    return create_record(db, "tickets", data)


@tickets_api.get("/tickets/{parent_id}/subtasks/{subtask_id}", response_model=Ticket, tags=["Subtasks"])
def get_subtask(parent_id: UUID, subtask_id: UUID, db: Database) -> DictRow:
    return read_record(db, "tickets", subtask_id, parent_id=parent_id)


@tickets_api.patch("/tickets/{parent_id}/subtasks/{subtask_id}", response_model=Ticket, tags=["Subtasks"])
def update_subtask(parent_id: UUID, subtask_id: UUID, body: SubtaskUpdate, db: Database) -> DictRow:
    changes = body.model_dump(exclude_unset=True)
    return update_record(db, "tickets", subtask_id, changes, parent_id=parent_id)


@tickets_api.delete("/tickets/{parent_id}/subtasks/{subtask_id}", status_code=204, tags=["Subtasks"])
def delete_subtask(parent_id: UUID, subtask_id: UUID, db: Database) -> None:
    delete_record(db, "tickets", subtask_id, parent_id=parent_id)


@tickets_api.get("/tickets/{ticket_id}/comments", response_model=list[Comment], tags=["Comments"])
def list_comments(ticket_id: UUID, db: Database) -> list[DictRow]:
    read_record(db, "tickets", ticket_id)
    return list_records(db, "comments", ticket_id=ticket_id)


@tickets_api.post("/tickets/{ticket_id}/comments", response_model=Comment, status_code=201, tags=["Comments"])
def create_comment(ticket_id: UUID, body: CommentCreate, db: Database) -> DictRow:
    read_record(db, "tickets", ticket_id)
    return create_record(db, "comments", {**body.model_dump(), "ticket_id": ticket_id})


@tickets_api.get("/tickets/{ticket_id}/comments/{comment_id}", response_model=Comment, tags=["Comments"])
def get_comment(ticket_id: UUID, comment_id: UUID, db: Database) -> DictRow:
    return read_record(db, "comments", comment_id, ticket_id=ticket_id)


@tickets_api.patch("/tickets/{ticket_id}/comments/{comment_id}", response_model=Comment, tags=["Comments"])
def update_comment(ticket_id: UUID, comment_id: UUID, body: CommentUpdate, db: Database) -> DictRow:
    changes = body.model_dump(exclude_unset=True)
    return update_record(db, "comments", comment_id, changes, ticket_id=ticket_id)


@tickets_api.delete("/tickets/{ticket_id}/comments/{comment_id}", status_code=204, tags=["Comments"])
def delete_comment(ticket_id: UUID, comment_id: UUID, db: Database) -> None:
    delete_record(db, "comments", comment_id, ticket_id=ticket_id)


app = FastAPI(title="Starter API", lifespan=lifespan)
app.add_middleware(RequestLoggingMiddleware)
api.include_router(session_router)
api.include_router(tickets_api)
app.include_router(api)
app.add_api_route("/aps/as/draft-ticket", generate_ticket_draft, methods=["POST"], tags=["AI"])

frontend_dist = PROJECT_ROOT / "frontend" / "dist"
if (frontend_dist / "index.html").is_file():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")

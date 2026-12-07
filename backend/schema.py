from datetime import datetime
from typing import Annotated, Literal, TypeVar
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from pydantic.json_schema import SkipJsonSchema

PlainText = Annotated[str, StringConstraints(pattern=r"^[^\x00]*$")]
Text = Annotated[PlainText, StringConstraints(strip_whitespace=True, min_length=1)]
Priority = Literal["low", "medium", "high"]
SubtaskTitle = Annotated[Text, StringConstraints(max_length=160)]
Value = TypeVar("Value", str, UUID)


def reject_null(value: Value | None) -> Value:
    if value is None:
        raise ValueError("Omit this field to leave it unchanged. It cannot be null.")
    return value


# Defaults represent omitted fields. Explicit null runs the validator.
PatchText = Annotated[Text | SkipJsonSchema[None], AfterValidator(reject_null)]
PatchUUID = Annotated[UUID | SkipJsonSchema[None], AfterValidator(reject_null)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Record(BaseModel):
    id: UUID
    created_at: datetime


class ProjectCreate(Input):
    name: Text
    description: PlainText | None = None
    created_by: UUID | None = None


class ProjectUpdate(Input):
    name: PatchText = None
    description: PlainText | None = None


class Project(ProjectCreate, Record):
    pass


class SubtaskCreate(Input):
    title: Text
    description: PlainText | None = None
    status: Text = "open"
    priority: Priority = "medium"
    created_by: UUID | None = None


class TicketFields(SubtaskCreate):
    project_id: UUID
    parent_id: UUID | None = None


class TicketCreate(TicketFields):
    subtasks: list[SubtaskTitle] = Field(default_factory=list, max_length=5)


class SubtaskUpdate(Input):
    title: PatchText = None
    description: PlainText | None = None
    status: PatchText = None


class TicketUpdate(SubtaskUpdate):
    project_id: PatchUUID = None
    parent_id: UUID | None = None


class Ticket(TicketFields, Record):
    pass


class TicketCreated(Ticket):
    subtasks: list[Ticket]


class TicketDraftRequest(Input):
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\r\n\x00]+$")]


class TicketDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: Annotated[Text, StringConstraints(max_length=160)]
    description: Annotated[Text, StringConstraints(max_length=2000)]
    priority: Priority
    subtasks: Annotated[list[SubtaskTitle], Field(min_length=3, max_length=5)]


class TicketPage(BaseModel):
    items: list[Ticket]
    limit: int
    offset: int
    has_more: bool


class CommentCreate(Input):
    body: Text
    author_id: UUID | None = None


class CommentUpdate(Input):
    body: PatchText = None


class Comment(CommentCreate, Record):
    ticket_id: UUID


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    llm_configured: bool
    database: Literal["unconfigured", "available", "unavailable"]


class GenerateRequest(BaseModel):
    prompt: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]


class GenerateResponse(BaseModel):
    text: str

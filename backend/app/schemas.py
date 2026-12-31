from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
EquipmentCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_upper=True,
        min_length=2,
        max_length=32,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9-]+$",
    ),
]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-f0-9-]{36}$")]
Strategy = Literal["bm25", "dense", "hybrid", "rerank", "rewrite", "agent"]
Role = Literal["admin", "employee"]
AnswerMode = Literal["extractive", "generative"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SearchInput(Input):
    query: Question
    strategy: Strategy = "hybrid"
    limit: Literal[1, 2, 3, 4, 5, 6, 7, 8, 9, 10] = 5
    equipment_code: EquipmentCode | None = None
    include_archived: bool = False


class ChatInput(Input):
    question: Question
    conversation_id: Identifier | None = None
    strategy: Strategy = "hybrid"
    language: Literal["en", "sv"] = "en"
    answer_mode: AnswerMode | None = None


class DemoInput(Input):
    role: Role
    workspace: Literal["forge", "harbor", "public"] = "forge"


class EquipmentInput(Input):
    code: EquipmentCode
    name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    description: Annotated[str, StringConstraints(max_length=1800)] = ""
    confirmed: Literal[True]


class MaintenanceInput(Input):
    serviced_on: date
    description: Annotated[str, StringConstraints(min_length=1, max_length=1800)]
    confirmed: Literal[True]


class FeedbackInput(Input):
    message_id: Identifier
    rating: Literal[-1, 1]
    comment: Annotated[str, StringConstraints(max_length=1000)] = ""


class ComparisonInput(Input):
    first: Identifier
    second: Identifier


class UploadMetadata(Input):
    title: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    version: Annotated[str, StringConstraints(min_length=1, max_length=40)]
    visibility: Literal["workspace", "admin"]
    equipment_code: EquipmentCode | None
    current: bool

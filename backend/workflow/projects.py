from django.db import transaction
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import Source, Workspace


class FileSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,60}\.js$")
    content: str = Field(min_length=1, max_length=8192)
    cases: list[list[int]] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def check_cases(self):
        if "\x00" in self.content:
            raise ValueError("Invalid source")
        if len({pair[0] for pair in self.cases if pair}) != len(self.cases):
            raise ValueError("Each input requires one expected result")
        if any(
            len(case) != 2 or any(not -(2**31) <= num < 2**31 for num in case)
            for case in self.cases
        ):
            raise ValueError("Cases require pairs of 32-bit integers")
        return self


class Project(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=80)
    files: list[FileSpec] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def unique_paths(self):
        if not self.name.strip() or "\x00" in self.name:
            raise ValueError("Invalid project name")
        if len({file.path.lower() for file in self.files}) != len(self.files):
            raise ValueError("Duplicate file name")
        return self


CHECKOUT = Project(
    name="checkout",
    files=[
        FileSpec(
            path="shipping.js",
            content="function calculate(cents) {\n  return cents > 5000 ? 0 : 500;\n}\n",
            cases=[[0, 500], [4999, 500], [5000, 0], [5001, 0]],
        ),
        FileSpec(
            path="discount.js",
            content="function calculate(cents) {\n  return Math.floor(cents / 10);\n}\n",
            cases=[[0, 0], [14, 1], [15, 2], [999, 100]],
        ),
    ],
)
GOAL = "Free shipping on orders of $50 or more; round a 10% discount to the nearest cent."
EDITS = {"shipping.js": ("> 5000", ">= 5000"), "discount.js": ("Math.floor", "Math.round")}


@transaction.atomic
def create_workspace(tenant, project=CHECKOUT):
    workspace = Workspace.objects.create(
        tenant=tenant, name=project.name, recipe="checkout" if project is CHECKOUT else ""
    )
    Source.objects.bulk_create(
        [Source(workspace=workspace, **file.model_dump()) for file in project.files]
    )
    return workspace

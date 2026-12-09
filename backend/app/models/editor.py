"""Validated Stage 5 editor document; geometry in millimetres."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator


class Point(BaseModel):
    x: float = Field(ge=-2000, le=2000, allow_inf_nan=False)
    y: float = Field(ge=-2000, le=2000, allow_inf_nan=False)


class TextLayer(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(max_length=256)
    type: Literal["text"]
    visible: bool
    locked: bool
    x: float = Field(ge=-2000, le=2000, allow_inf_nan=False)
    baseline: float = Field(ge=-2000, le=2000, allow_inf_nan=False)
    width: float = Field(ge=11, le=210, allow_inf_nan=False)
    text: str = Field(max_length=50000)
    profileId: str = Field(max_length=128)
    xHeight: float = Field(ge=1.5, le=2.2, allow_inf_nan=False)
    ascender: float = Field(ge=0, le=20, allow_inf_nan=False)
    descender: float = Field(ge=0, le=20, allow_inf_nan=False)
    letterSpacing: float | None = Field(default=None, ge=-0.05, le=0.45, allow_inf_nan=False)
    wordSpacing: float | None = Field(default=None, ge=0.45, le=1.25, allow_inf_nan=False)
    linePitch: float | None = Field(default=None, gt=3, le=30, allow_inf_nan=False)
    align: Literal["left", "center", "right"] | None = None


class LineLayer(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(max_length=256)
    type: Literal["line"]
    visible: bool
    locked: bool
    points: list[Point] = Field(min_length=2, max_length=10000)
    arrow: bool


class Page(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(max_length=256)
    guides: list[Annotated[float, Field(ge=0, le=297, allow_inf_nan=False)]] = Field(max_length=1000)
    layers: list[Annotated[TextLayer | LineLayer, Field(discriminator="type")]] = Field(max_length=1000)


class EditorDocument(BaseModel):
    pages: list[Page] = Field(min_length=1, max_length=50)
    activePageId: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def check_ids(self) -> EditorDocument:
        page_ids = [p.id for p in self.pages]
        if len(set(page_ids)) != len(page_ids) or self.activePageId not in page_ids:
            raise ValueError("Неверные идентификаторы страниц редактора")
        for page in self.pages:
            ids = [layer.id for layer in page.layers]
            if len(set(ids)) != len(ids):
                raise ValueError("Повторяются идентификаторы слоёв")
        return self


class EditorSaveRequest(BaseModel):
    name: str = Field(default="Без названия", max_length=120)
    editor: EditorDocument

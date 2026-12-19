from pydantic import BaseModel
from typing import Optional, List, Any
from datetime import date


class PageResponse(BaseModel):
    items: List[Any]
    total: int
    page: int
    page_size: int


class StatusUpdate(BaseModel):
    单据状态: str

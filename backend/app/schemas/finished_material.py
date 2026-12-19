from pydantic import BaseModel
from typing import Optional


class FinishedMaterialBase(BaseModel):
    编码: Optional[str] = None
    名称: Optional[str] = None
    描述: Optional[str] = None
    类别编码: Optional[str] = None
    类别名称: Optional[str] = None


class FinishedMaterialCreate(FinishedMaterialBase):
    pass


class FinishedMaterialUpdate(FinishedMaterialBase):
    pass


class FinishedMaterialOut(FinishedMaterialBase):
    id: int

    model_config = {"from_attributes": True}

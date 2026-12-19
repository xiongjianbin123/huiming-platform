from pydantic import BaseModel
from typing import Optional


class RawMaterialBase(BaseModel):
    编码: Optional[str] = None
    名称: Optional[str] = None
    规格型号: Optional[str] = None
    数据状态: Optional[str] = None
    禁用状态: Optional[str] = None
    物料属性: Optional[str] = None
    基本单位: Optional[str] = None
    已使用: Optional[str] = None


class RawMaterialCreate(RawMaterialBase):
    pass


class RawMaterialUpdate(RawMaterialBase):
    pass


class RawMaterialOut(RawMaterialBase):
    id: int

    model_config = {"from_attributes": True}

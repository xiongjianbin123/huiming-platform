from datetime import datetime
from typing import Optional


def iso_utc(dt: Optional[datetime]) -> Optional[str]:
    """序列化一个裸 UTC datetime 为带 Z 后缀的 ISO 字符串，避免前端 new Date() 把它误当成本地时间解析"""
    if dt is None:
        return None
    return dt.isoformat() + "Z"

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database_wms import get_wms_db as get_db
from app.deps_wms_auth import get_current_wms_admin, get_current_wms_user
from app.models.wms import WmsApprovalChainStep, WmsUser

router = APIRouter()


class ChainStepBody(BaseModel):
    label: str
    approver_user_id: int


class UpdateChainBody(BaseModel):
    steps: List[ChainStepBody]


def _step_out(step: WmsApprovalChainStep):
    return {
        "id": step.id,
        "stepOrder": step.step_order,
        "label": step.label,
        "approverUserId": step.approver_user_id,
        "approverName": step.approver.display_name if step.approver else None,
    }


@router.get("/")
def get_chain(
    _user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    steps = (
        db.query(WmsApprovalChainStep)
        .filter(WmsApprovalChainStep.is_active.is_(True))
        .order_by(WmsApprovalChainStep.step_order)
        .all()
    )
    return [_step_out(s) for s in steps]


@router.put("/")
def update_chain(
    body: UpdateChainBody,
    _admin: WmsUser = Depends(get_current_wms_admin),
    db: Session = Depends(get_db),
):
    if not body.steps:
        raise HTTPException(400, "审批链至少需要一个审批步骤")

    approver_ids = [s.approver_user_id for s in body.steps]
    existing_users = db.query(WmsUser.id).filter(WmsUser.id.in_(approver_ids)).all()
    if len({r[0] for r in existing_users}) != len(set(approver_ids)):
        raise HTTPException(400, "存在无效的审批人")

    db.query(WmsApprovalChainStep).delete()
    for i, s in enumerate(body.steps, start=1):
        db.add(WmsApprovalChainStep(step_order=i, label=s.label, approver_user_id=s.approver_user_id))
    db.commit()

    steps = db.query(WmsApprovalChainStep).order_by(WmsApprovalChainStep.step_order).all()
    return [_step_out(s) for s in steps]

"""Admin-authored campaign messages (COMPANION_SPEC §17).

Admin only. The work lives in app/core/campaigns.py; these handlers resolve the campaign,
check its state and translate.
"""

from fastapi import APIRouter, status
from sqlalchemy import func, select

from app.applink import text as sms_text
from app.core import campaigns as service
from app.core import districts
from app.core.deps import AdminUser, DbSession
from app.core.errors import ApiError
from app.models import Campaign, CampaignAudience, CampaignRecipient, CampaignStatus
from app.schemas.campaigns import (
    BatchOut,
    CampaignDetail,
    CampaignOut,
    CampaignPreview,
    CancelledOut,
    CreateCampaignRequest,
    ReachOut,
    SmsCost,
    UpdateCampaignRequest,
)

router = APIRouter(prefix="/admin/campaigns", tags=["campaigns"])


def _get(db: DbSession, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise ApiError(404, "not_found")
    return campaign


def _draft(db: DbSession, campaign_id: int) -> Campaign:
    campaign = _get(db, campaign_id)
    if campaign.status != CampaignStatus.draft:
        raise ApiError(409, "campaign_not_draft")
    return campaign


def _check_district(audience: CampaignAudience | None, district: str | None) -> None:
    if audience == CampaignAudience.district and not districts.is_district(district or ""):
        raise ApiError(422, "unknown_district", detail={"field": "district"})


def _sms_cost(campaign: Campaign) -> SmsCost:
    return SmsCost(
        encoding_bn=sms_text.encoding(campaign.sms_text_bn),
        segments_bn=sms_text.segments(campaign.sms_text_bn),
        encoding_en=sms_text.encoding(campaign.sms_text_en),
        segments_en=sms_text.segments(campaign.sms_text_en),
    )


def _reach_out(reach: service.Reach) -> ReachOut:
    return ReachOut(
        targeted=reach.targeted,
        in_app=reach.in_app,
        sms_queued=reach.sms_queued,
        skipped=reach.skipped,
    )


def _sent_reach(db: DbSession, campaign: Campaign) -> ReachOut:
    """The real outcome of a campaign that has already been sent, from its recipient rows."""
    rows = db.execute(
        select(CampaignRecipient.sms_state, func.count())
        .where(CampaignRecipient.campaign_id == campaign.id)
        .group_by(CampaignRecipient.sms_state)
    ).all()
    reach = service.Reach()
    for state, count in rows:
        reach.targeted += count
        reach.in_app += count
        if state == service.SENDABLE:
            reach.sms_queued += count
        else:
            reach.skipped[state.value] = reach.skipped.get(state.value, 0) + count
    return _reach_out(reach)


@router.get("", operation_id="listCampaigns")
def list_campaigns(_: AdminUser, db: DbSession) -> list[CampaignOut]:
    rows = db.scalars(select(Campaign).order_by(Campaign.created_at.desc()))
    return [CampaignOut.model_validate(row) for row in rows]


@router.post("", operation_id="createCampaign", status_code=status.HTTP_201_CREATED)
def create_campaign(body: CreateCampaignRequest, admin: AdminUser, db: DbSession) -> CampaignOut:
    _check_district(body.audience, body.district)
    campaign = Campaign(
        **body.model_dump(exclude={"roles", "district"}),
        roles=[role.value for role in body.roles],
        district=body.district if body.audience == CampaignAudience.district else None,
        created_by=admin.id,
    )
    db.add(campaign)
    db.commit()
    return CampaignOut.model_validate(campaign)


@router.get("/{campaign_id}", operation_id="getCampaign")
def get_campaign(campaign_id: int, _: AdminUser, db: DbSession) -> CampaignDetail:
    campaign = _get(db, campaign_id)
    reach = (
        _reach_out(service.preview(db, campaign))
        if campaign.status == CampaignStatus.draft
        else _sent_reach(db, campaign)
    )
    return CampaignDetail(
        campaign=CampaignOut.model_validate(campaign), reach=reach, sms=_sms_cost(campaign)
    )


@router.patch("/{campaign_id}", operation_id="updateCampaign")
def update_campaign(
    campaign_id: int, body: UpdateCampaignRequest, _: AdminUser, db: DbSession
) -> CampaignOut:
    campaign = _draft(db, campaign_id)
    changes = body.model_dump(exclude_unset=True)
    if "roles" in changes and changes["roles"] is not None:
        changes["roles"] = [role.value for role in changes["roles"]]
    audience = changes.get("audience", campaign.audience)
    district = changes.get("district", campaign.district)
    _check_district(audience, district)
    for name, value in changes.items():
        if value is not None:
            setattr(campaign, name, value)
    if campaign.audience != CampaignAudience.district:
        campaign.district = None
    db.commit()
    return CampaignOut.model_validate(campaign)


@router.delete(
    "/{campaign_id}", operation_id="deleteCampaign", status_code=status.HTTP_204_NO_CONTENT
)
def delete_campaign(campaign_id: int, _: AdminUser, db: DbSession) -> None:
    campaign = _draft(db, campaign_id)
    db.delete(campaign)
    db.commit()


@router.post("/{campaign_id}/preview", operation_id="previewCampaign")
def preview_campaign(campaign_id: int, _: AdminUser, db: DbSession) -> CampaignPreview:
    """A dry run: resolves the audience and counts the cost. Sends nothing, changes nothing."""
    campaign = _get(db, campaign_id)
    reach = service.preview(db, campaign)
    cost = _sms_cost(campaign)
    # Bangla is the default locale, so its segment count is the honest estimate.
    per_message = cost.segments_bn if campaign.send_sms else 0
    return CampaignPreview(
        reach=_reach_out(reach),
        sms=cost,
        estimated_sms_messages=reach.sms_queued * per_message,
    )


@router.post("/{campaign_id}/send", operation_id="sendCampaign")
def send_campaign(campaign_id: int, _: AdminUser, db: DbSession) -> CampaignDetail:
    campaign = _get(db, campaign_id)
    service.send(db, campaign)
    return CampaignDetail(
        campaign=CampaignOut.model_validate(campaign),
        reach=_sent_reach(db, campaign),
        sms=_sms_cost(campaign),
    )


@router.post("/{campaign_id}/send-sms-batch", operation_id="sendCampaignSmsBatch")
def send_sms_batch(campaign_id: int, _: AdminUser, db: DbSession) -> BatchOut:
    """Sends one paced batch. The admin UI calls this until `remaining` is 0."""
    campaign = _get(db, campaign_id)
    result = service.send_sms_batch(db, campaign)
    return BatchOut(
        sent=result.sent,
        failed=result.failed,
        skipped=result.skipped,
        remaining=result.remaining,
    )


@router.post("/{campaign_id}/cancel", operation_id="cancelCampaign")
def cancel_campaign(campaign_id: int, _: AdminUser, db: DbSession) -> CancelledOut:
    campaign = _get(db, campaign_id)
    return CancelledOut(dropped=service.cancel(db, campaign))

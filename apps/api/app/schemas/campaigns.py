from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models import CampaignAudience, CampaignKind, CampaignStatus, Role

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
# Four UCS-2 segments' worth. A Bangla SMS fits 70 characters per segment, so the composer
# shows a live count rather than relying on this bound (app/applink/text.py).
SmsText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=640)]
SourceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
DistrictCode = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]


class CampaignBase(BaseModel):
    kind: CampaignKind
    # Who the notice is from, shown to the reader: a vetted public-health message must not read
    # as if Shohojatri wrote it.
    source_name: SourceName
    title_bn: Title
    title_en: Title
    body_bn: Body
    body_en: Body
    sms_text_bn: SmsText = ""
    sms_text_en: SmsText = ""
    audience: CampaignAudience = CampaignAudience.everyone
    district: DistrictCode | None = None
    roles: list[Role] = [Role.parent]
    send_sms: bool = False


class CreateCampaignRequest(CampaignBase):
    pass


class UpdateCampaignRequest(BaseModel):
    """Every field optional; only a draft can be edited."""

    kind: CampaignKind | None = None
    source_name: SourceName | None = None
    title_bn: Title | None = None
    title_en: Title | None = None
    body_bn: Body | None = None
    body_en: Body | None = None
    sms_text_bn: SmsText | None = None
    sms_text_en: SmsText | None = None
    audience: CampaignAudience | None = None
    district: DistrictCode | None = None
    roles: list[Role] | None = None
    send_sms: bool | None = None


class SmsCost(BaseModel):
    """What one SMS of this campaign costs to send, per language."""

    encoding_bn: str
    segments_bn: int
    encoding_en: str
    segments_en: int


class CampaignOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: CampaignKind
    source_name: str
    title_bn: str
    title_en: str
    body_bn: str
    body_en: str
    sms_text_bn: str
    sms_text_en: str
    audience: CampaignAudience
    district: str | None
    roles: list[str]
    send_sms: bool
    status: CampaignStatus
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ReachOut(BaseModel):
    targeted: int
    in_app: int
    sms_queued: int
    # SmsState value -> count, so the admin sees where the audience went rather than one number.
    skipped: dict[str, int]


class CampaignPreview(BaseModel):
    reach: ReachOut
    sms: SmsCost
    # sms_queued x segments: what sending would actually cost.
    estimated_sms_messages: int


class CampaignDetail(BaseModel):
    campaign: CampaignOut
    reach: ReachOut
    sms: SmsCost


class BatchOut(BaseModel):
    sent: int
    failed: int
    skipped: int
    remaining: int


class CancelledOut(BaseModel):
    dropped: int

"""SQLAlchemy models. Import every model module here so Alembic autogenerate sees it."""

from app.models.access import AccessGrant, AccessRequest, AccessRequestStatus, GrantScope
from app.models.activity import AuditLog, Notification, NotificationKind
from app.models.base import Base
from app.models.chat import ChatMessage, ChatRole, Conversation, ConversationMode
from app.models.child import Child, ChildStatus, Sex
from app.models.companion import (
    Characteristics,
    Goal,
    GoalProgress,
    GoalStatus,
    Log,
    LogDomain,
    LogType,
    LogVersion,
    LogVisibility,
)
from app.models.messaging import (
    Campaign,
    CampaignAudience,
    CampaignKind,
    CampaignRecipient,
    CampaignStatus,
    ConsentAction,
    ConsentSource,
    SmsChannel,
    SmsConsentEvent,
    SmsState,
)
from app.models.payments import CaasCharge, CaasChargeState
from app.models.review import ScreeningReview
from app.models.screening import (
    Informant,
    ReportShare,
    ReviewDecision,
    Screening,
    ScreeningAnswer,
    ScreeningStatus,
    ScreeningTask,
)
from app.models.usage import (
    AppLinkEvent,
    AppLinkEventKind,
    LlmUsage,
    OtpChallenge,
    OtpPurpose,
    RateLimitHit,
)
from app.models.user import Locale, RefreshToken, Role, User

__all__ = [
    "AccessGrant",
    "AccessRequest",
    "AccessRequestStatus",
    "AppLinkEvent",
    "AppLinkEventKind",
    "AuditLog",
    "Base",
    "CaasCharge",
    "CaasChargeState",
    "Campaign",
    "CampaignAudience",
    "CampaignKind",
    "CampaignRecipient",
    "CampaignStatus",
    "Characteristics",
    "ChatMessage",
    "ChatRole",
    "Child",
    "ChildStatus",
    "ConsentAction",
    "ConsentSource",
    "Conversation",
    "ConversationMode",
    "Goal",
    "GoalProgress",
    "GoalStatus",
    "GrantScope",
    "Informant",
    "LlmUsage",
    "Locale",
    "Log",
    "LogDomain",
    "LogType",
    "LogVersion",
    "LogVisibility",
    "Notification",
    "NotificationKind",
    "OtpChallenge",
    "OtpPurpose",
    "RateLimitHit",
    "RefreshToken",
    "ReportShare",
    "ReviewDecision",
    "Role",
    "Screening",
    "ScreeningAnswer",
    "ScreeningReview",
    "ScreeningStatus",
    "ScreeningTask",
    "Sex",
    "SmsChannel",
    "SmsConsentEvent",
    "SmsState",
    "User",
]

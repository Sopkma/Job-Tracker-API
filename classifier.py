import re

from models import Application, Status

#Order matters, the first group that matches wins

RULES: list[tuple[Status, list[str]]] = [
    (Status.offer, [
        "pleased to offer",
        "extend an offer",
        "offer letter",
        "excited to offer",
    ]),
    (Status.rejected, [
        "unfortunately",
        "not moving forward",
        "other candidates",
        "decided not to proceed",
        "will not be proceeding",
    ]),
    (Status.interviewing, [
        "schedule an interview",
        "phone screen",
        "interview",
        "next steps",
        "your availability",
    ]),
    (Status.applied, [
        "thank you for applying",
        "received your application",
        "application received",
    ])
]

#higher number = further along, statuses only ever move forward
RANK: dict[Status, int] = {
    Status.saved: 0,
    Status.applied: 1,
    Status.interviewing: 2,
    Status.offer: 3,
    Status.rejected: 4, 
}

def classify_email(text: str) -> Status | None:
    lowered = text.lower()
    for status, phrases in RULES:
        if any(phrase in lowered for phrase in phrases):
            return status
    return None

def find_matching_application(
        applications: list[Application], text: str
) -> Application | None:
    lowered = text.lower()
    matches = [
        a
        for a in applications
        if re.search(rf"\b{re.escape(a.company.lower())}\b", lowered)
    ]
    if not matches:
        return None
    return max(matches, key=lambda a: a.id)

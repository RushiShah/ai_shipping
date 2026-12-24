from fastapi import APIRouter, Depends

from app.identity.deps import Context, require
from app.identity.models import Organization
from app.identity.schemas import OrganizationRef

router = APIRouter(tags=["administration"])


@router.get("/organization")
def get_organization(context: Context = Depends(require("organization:view"))) -> OrganizationRef:
    return OrganizationRef.model_validate(context.db.get_one(Organization, context.org_id))

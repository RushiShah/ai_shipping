from fastapi import APIRouter, Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import metrics
from app.assistant import router as assistant_router
from app.audit import router as audit_router
from app.carriers import router as carriers_router
from app.compliance import router as compliance_router
from app.config import settings
from app.dashboard import router as dashboard_router
from app.db import get_db
from app.demo import router as demo_router
from app.documents import files, sets_router
from app.documents import router as documents_router
from app.errors import install_error_handlers
from app.headers import install_headers
from app.identity import admin_router, auth_router
from app.importexport import router as csv_router
from app.invoices import router as invoices_router
from app.knowledge import router as knowledge_router
from app.limits import BodyLimit
from app.logging import install_logging
from app.metrics import install_metrics
from app.operations import automation_router
from app.operations import router as operations_router
from app.performance import router as performance_router
from app.pricing import router as pricing_router
from app.ratelimit import install_rate_limit
from app.reports import router as reports_router
from app.risk import router as risk_router
from app.shipments import router as shipments_router

_production = settings.env == "production"
app = FastAPI(
    title="Logistics Intelligence API",
    version="1.0.0",
    docs_url=None if _production else "/docs",
    redoc_url=None,
    openapi_url=None if _production else "/openapi.json",
)
install_error_handlers(app)
install_rate_limit(app)
install_headers(app)
install_metrics(app)
install_logging(app)
# Room for the multipart wrapping around a file of exactly the maximum size.
for upload_path in ("/api/v1/documents", "/api/v1/freight-invoices"):
    app.add_middleware(BodyLimit, path=upload_path, max_bytes=files.MAX_BYTES + 64 * 1024)

api = APIRouter(prefix="/api/v1")


@api.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@api.get("/ready")
def ready(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("select 1"))
    return {"status": "ready"}


api.include_router(auth_router.router)
api.include_router(assistant_router.router)
api.include_router(admin_router.router)
api.include_router(audit_router.router)
api.include_router(carriers_router.router)
api.include_router(pricing_router.router)
api.include_router(performance_router.router)
api.include_router(performance_router.compare_router)
api.include_router(csv_router.router)  # before /shipments/{id}
api.include_router(shipments_router.router)
api.include_router(documents_router.router)
api.include_router(sets_router.router)
api.include_router(invoices_router.router)
api.include_router(invoices_router.shipment_router)
api.include_router(demo_router.router)
api.include_router(dashboard_router.router)
api.include_router(risk_router.router)
api.include_router(operations_router.router)
api.include_router(operations_router.actions_router)
api.include_router(automation_router.router)
api.include_router(compliance_router.router)
api.include_router(reports_router.router)
api.include_router(knowledge_router.router)
api.include_router(metrics.router)
app.include_router(api)

"""Imports every table definition. A process that does not load the API needs them all, or
foreign keys cannot be resolved when it saves."""

import app.assistant.models  # noqa: F401
import app.audit.models  # noqa: F401
import app.carriers.models  # noqa: F401
import app.compliance.models  # noqa: F401
import app.documents.models  # noqa: F401
import app.identity.models  # noqa: F401
import app.invoices.models  # noqa: F401
import app.knowledge.models  # noqa: F401
import app.operations.models  # noqa: F401
import app.pricing.models  # noqa: F401
import app.reports.models  # noqa: F401
import app.risk.models  # noqa: F401
import app.shipments.models  # noqa: F401
import app.tracking.models  # noqa: F401

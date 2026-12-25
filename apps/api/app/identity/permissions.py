"""Permission strings (`module:action`) and the role templates each organization starts with."""

_ACTIONS: dict[str, tuple[str, ...]] = {
    "organization": ("view", "update"),
    "users": ("view", "create", "update"),
    "roles": ("view", "create", "update"),
    "projects": ("view", "create", "update"),
    "audit": ("view",),
    "carriers": ("view", "create", "update", "delete"),
    "shipments": ("view", "create", "update", "delete", "cancel", "export"),
    "dashboard": ("view",),
    "documents": ("view", "create", "update", "delete"),
    "invoices": ("view", "create", "update", "approve"),
    "demo": ("execute",),
    "assistant": ("use",),
    "exceptions": ("view", "create", "update"),
    "approvals": ("view", "decide"),
}

ALL: frozenset[str] = frozenset(f"{m}:{a}" for m, actions in _ACTIONS.items() for a in actions)


def _module(name: str) -> set[str]:
    return {p for p in ALL if p.startswith(f"{name}:")}


_READ = {"assistant:use", "carriers:view", "dashboard:view", "documents:view", "projects:view"}
_REVIEW = {"documents:create", "documents:update"}
_WORK = _module("exceptions") | {"approvals:view"}

ROLE_TEMPLATES: dict[str, frozenset[str]] = {
    "org_admin": ALL,
    "ops_manager": frozenset(
        _module("shipments")
        | _module("documents")
        | _module("exceptions")
        | _module("approvals")
        | _READ
        | {"invoices:view"}
        | {"carriers:create", "carriers:update", "users:view", "organization:view", "audit:view"}
    ),
    "operator": frozenset(
        _READ
        | _REVIEW
        | _WORK
        | {"shipments:view", "shipments:create", "shipments:update", "shipments:export"}
    ),
    "finance": frozenset(
        _READ
        | _WORK
        | {"shipments:view", "shipments:export"}
        | {"invoices:view", "invoices:create", "invoices:update"}
    ),
    "compliance": frozenset(_READ | _REVIEW | _WORK | {"shipments:view", "shipments:export"}),
    "viewer": frozenset(_READ | {"shipments:view", "exceptions:view"}),
}

ROLE_NAMES: dict[str, str] = {
    "org_admin": "Organization Administrator",
    "ops_manager": "Operations Manager",
    "operator": "Shipment Operator",
    "finance": "Finance / Accounts",
    "compliance": "Compliance",
    "viewer": "Analyst / Viewer",
}

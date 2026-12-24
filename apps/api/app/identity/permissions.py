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
    "demo": ("execute",),
}

ALL: frozenset[str] = frozenset(f"{m}:{a}" for m, actions in _ACTIONS.items() for a in actions)


def _module(name: str) -> set[str]:
    return {p for p in ALL if p.startswith(f"{name}:")}


_READ = {"carriers:view", "dashboard:view", "projects:view"}

ROLE_TEMPLATES: dict[str, frozenset[str]] = {
    "org_admin": ALL,
    "ops_manager": frozenset(
        _module("shipments")
        | _READ
        | {"carriers:create", "carriers:update", "users:view", "organization:view", "audit:view"}
    ),
    "operator": frozenset(
        _READ | {"shipments:view", "shipments:create", "shipments:update", "shipments:export"}
    ),
    "finance": frozenset(_READ | {"shipments:view", "shipments:export"}),
    "compliance": frozenset(_READ | {"shipments:view", "shipments:export"}),
    "viewer": frozenset(_READ | {"shipments:view"}),
}

ROLE_NAMES: dict[str, str] = {
    "org_admin": "Organization Administrator",
    "ops_manager": "Operations Manager",
    "operator": "Shipment Operator",
    "finance": "Finance / Accounts",
    "compliance": "Compliance",
    "viewer": "Analyst / Viewer",
}

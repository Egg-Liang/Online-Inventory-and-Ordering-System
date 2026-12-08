"""The permission checkboxes on the Assign Roles page.

* Owner  - always has every permission (cannot be reduced, so the shop cannot lock itself out).
* Staff  - the Owner ticks which of the permissions below they get.
* Customer - fixed: can only see their own home page.

"Manage users" and "Manage roles" stay Owner-only, because anyone who could
create users or change roles could make themselves an Owner.
"""

PERMISSIONS = [
    ("products", "Manage products"), ("suppliers", "Manage suppliers"),
    ("orders", "Manage orders"), ("customers", "Manage customers"),
    ("invoices", "Manage invoices"), ("users", "Manage users"),
    ("roles", "Manage roles"), ("dashboard", "View dashboard"),
]
ALL_KEYS = [k for k, _ in PERMISSIONS]
OWNER_ONLY = ["users", "roles"]
STAFF_ASSIGNABLE = [k for k in ALL_KEYS if k not in OWNER_ONLY]

# What each role gets when nothing special was ticked.
ROLE_PERMISSIONS = {
    "owner": list(ALL_KEYS),
    "staff": ["products", "suppliers", "orders", "customers", "invoices", "dashboard"],
    "customer": ["dashboard"],
}

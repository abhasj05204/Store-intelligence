# Store permissions

Owner/admin retain organization-wide permissions. Operator/viewer must
be assigned to each store; after migration existing limited-role members
have no store access until explicitly assigned. The store list is filtered.
All limited-role store routes enforce assignments.

An owner/admin can PUT the store's /assignments endpoint with JSON
{"issuer":"<configured issuer>","subject":"<existing member subject>"}.
DELETE with the same body revokes the assignment. Both operations are
idempotent. The referenced member must already exist and have a limited role.
Membership provisioning remains an administrator operation.

These are API-level authorization checks and relational constraints, not
PostgreSQL RLS. Direct privileged database access and trusted worker
operations remain outside this HTTP authorization boundary.

# Administrator authorization

## Current state

One administrator role. Any authenticated administrator can manage every
clinic. `get_current_admin` is applied as a router-level dependency on
the five admin routers: clinics, optometrists, services, schedules and
clinic knowledge.

This is deliberate while the practice has a single administrator. The
notes below record the intended design so it is not re-derived later.

## Planned model

Each clinic will need its own login so clinic staff can view and manage
the bookings at their location. Appointments contain patient health
information, so this is the authorization boundary that matters most.

Two roles:

- `practice_owner` — Dr. Shaikh and the developer. Full access.
- `clinic_admin` — staff at one or more clinics.

An `admin_clinics` link table rather than a `clinic_id` column on
`admins`: one person may cover two of the practice's locations, and the
link table costs nothing now while a column would need a migration later.

Existing administrator rows become `practice_owner`.

## Resource rules

The rules are not uniform, so this is not one dependency applied
everywhere.

| Resource | Access |
|---|---|
| Clinic knowledge (hours, parking, accessibility) | clinic admin, own clinics only |
| Working schedules | clinic admin, own clinics only |
| Appointments at a clinic | clinic admin, own clinics only |
| Creating and deleting clinics | practice owner |
| Optometrist roster | practice owner |
| Service catalogue | practice owner |
| Per-clinic appointment price | clinic admin, own clinics only |
| Practice knowledge (OHIP, services, credentials) | practice owner |

Practice knowledge is owner-only because it is shared by every clinic:
one clinic editing the OHIP wording changes what the assistant tells
another clinic's patients.

## Keep this property

`list_appointments` takes `patient_id` as a mandatory keyword-only
argument, so it cannot be called without a patient scope. Do not relax
that to serve the clinic view. Add a separate function instead:

    def list_clinic_appointments(db: Session, *, clinic_id: int, ...)

Two functions, each requiring its own scope, means neither can be called
unscoped by mistake. Making `patient_id` optional would turn a guarantee
the type checker enforces into a runtime check whose failure mode is
returning every patient's appointments to a front-desk login.

## Known gaps to close alongside this work

- There is no administrator endpoint for `practice_knowledge`. It is
  currently written by `scripts/seed_practice_data.py` only. The owner
  needs a real way to edit the most legally sensitive content the
  assistant repeats.
- Administrators are created by `optometry/admin/cli.py`. Clinic admins
  will need a creation or invitation flow with a first-password path.
- Router-level `Depends(get_current_admin)` will have to move to
  per-route dependencies, because create and update on the same resource
  belong to different roles.
- Clinic staff reading patient appointments needs an access audit log to
  meet PHIPA expectations. There is no audit logging today.
- The practice knowledge endpoints currently accept any authenticated
  administrator. When roles land they become practice-owner only; this is
  one dependency change on that router, not a restructuring.
- Removing a practice knowledge topic in the admin page takes effect
  immediately with no confirmation step. Add one before anyone other than
  the developer uses that page: deleting a topic silently changes what the
  assistant tells every patient.
  
## Suggested order

1. Roles, link table, `require_clinic_access`, enforcement on clinic
   knowledge and schedules, with a 403 test per protected route.
2. Owner-only lockdown of clinics, optometrists and services. Practice
   knowledge administrator endpoints.
3. Clinic administrator creation and first-password flow. Admin UI.
4. Clinic appointment views, built scoped from the start, with audit
   logging.
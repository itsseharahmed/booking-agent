# Optometry Booking Agent

Online booking for a multi-location optometry practice. Patients book through a
chat assistant or a regular booking page; staff run the day from an admin
area.

## Features

**Patients**

- Book on the booking page: pick a service, see openings at every clinic, pick
  a time.
- Or book through the chat assistant, which also answers questions about the
  practice from its own knowledge base.
- See upcoming and past appointments, and cancel an upcoming one.
- Email confirmations, cancellation notices and day-before reminders.
- Accounts with password reset and password change.

**Staff and owner**

- Front desk: find a patient and book or cancel on their behalf.
- Day sheet of bookings per clinic.
- Manage clinics, optometrists, weekly shifts, services, prices and the
  information the assistant answers from.
- Team management by invitation; owner and staff roles, with staff limited to
  their clinics.
- Activity log (owner only) of bookings, cancellations, new patients,
  invitations, clinic and shift changes, optometrists being switched on or off,
  and deletions.
- Delete a clinic, optometrist or service once it has no upcoming bookings;
  past appointments keep its name.

**Safety rules the code enforces**

- The assistant can only propose a booking. The patient approves the exact
  clinic, time and price on screen before anything is written.
- Every booking is rechecked on the server: the slot must still be free and
  the price must match what the patient saw.
- The database rejects overlapping appointments for the same optometrist.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, React Router |
| Backend | Python 3.11+, FastAPI, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 17 with pgvector |
| Cache, rate limits, confirmations | Redis |
| Assistant | LangGraph, Groq (`openai/gpt-oss-20b`) |
| Email | Gmail SMTP or Resend |
| Tests and checks | Pytest, Vitest, React Testing Library, Ruff, mypy, oxlint |

## Project structure

```text
booking-agent/
├── apps/
│   ├── api/                  FastAPI backend
│   │   ├── src/optometry/
│   │   │   ├── agent/        assistant graph, prompt and tools
│   │   │   ├── api/          HTTP routes
│   │   │   ├── availability/ slot calculation
│   │   │   ├── booking/      creating and cancelling appointments
│   │   │   ├── catalog/      deleting clinics, optometrists, services
│   │   │   ├── knowledge/    knowledge base and embeddings
│   │   │   ├── notifications/ email and reminders
│   │   │   └── db/           models and session
│   │   ├── migrations/       Alembic migrations
│   │   ├── scripts/          seeding and knowledge tools
│   │   └── tests/
│   └── web/                  React frontend
├── infrastructure/
│   └── compose.yaml          PostgreSQL and Redis for local development
├── docs/
├── .env.example
└── verify.ps1                runs every check
```

## Getting started

### Prerequisites

- Python 3.11 or newer
- Node.js 22 or newer
- Docker Desktop
- A Groq API key, for the assistant

The commands below are for Windows PowerShell. On macOS or Linux, use
`.venv/bin/python` instead of `.\.venv\Scripts\python.exe`.

### 1. Configure

```powershell
git clone https://github.com/itsseharahmed/booking-agent.git
cd booking-agent
copy .env.example .env
```

In `.env`, set at least `JWT_SECRET_KEY` and `GROQ_API_KEY`. The database and
Redis settings already match `infrastructure/compose.yaml`. With
`EMAIL_PROVIDER=log`, emails are written to the API log instead of being sent.

### 2. Start PostgreSQL and Redis

```powershell
docker compose -f infrastructure/compose.yaml up -d
docker exec optometry-postgres psql -U optometry -d postgres -c "CREATE DATABASE optometry_booking_test;"
```

The second command creates the test database. Run it once; it fails harmlessly
if the database already exists.

### 3. Set up the backend

```powershell
cd apps\api
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe scripts\seed_practice_data.py
.\.venv\Scripts\python.exe -m optometry.admin.cli
```

- The migration builds the development database. `verify.ps1` migrates the
  test database itself.
- The seed script adds the practice information, the services and HavenView
  Optics. It only adds what is missing, so it is safe to run again. Its first
  run downloads the embedding model.
- The last command creates the owner account you sign in to the admin area
  with.

### 4. Run

API, from `apps/api`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn optometry.main:app --reload
```

Frontend, in a second terminal:

```powershell
cd apps\web
npm install
npm run dev
```

| | Address |
|---|---|
| Patient app | http://localhost:5173 |
| Admin area | http://localhost:5173/admin |
| API documentation | http://127.0.0.1:8000/docs |
| Health / readiness | `/health`, `/health/ready` |

In the admin area, add the other clinics, optometrists and their weekly shifts
before booking.

## Checks

From the repository root:

```powershell
.\verify.ps1
```

It migrates the test database, then runs the backend tests, Ruff lint and
format checks, mypy, and the frontend tests, type check, lint and build. It
stops with a list of what failed. Logs are written to `logs/`.

The test suite uses its own database and Redis database 1, and never sends
real email.

## Configuration

Everything is read from `.env` in the repository root; `.env.example`
documents each setting. The ones you are most likely to change:

| Setting | Purpose |
|---|---|
| `JWT_SECRET_KEY` | Signs sign-in tokens. Required. |
| `GROQ_API_KEY` | The assistant's model. |
| `EMAIL_PROVIDER` | `smtp`, `resend` or `log`. |
| `EMAIL_FROM_ADDRESS`, `SMTP_USERNAME`, `SMTP_PASSWORD` | Sending through Gmail; use an app password. |
| `APP_BASE_URL` | The address used in links in emails. |
| `REMINDERS_ENABLED` | Turns on day-before reminder emails. |

## Data

Use synthetic patient data only. Do not send real patient information to the
assistant's model provider.

## License

No license has been selected. All rights reserved.
# ClinicOn CareSync

[Open the hospital website](https://clinicon-caresync.onrender.com/) · [Find a doctor](https://clinicon-caresync.onrender.com/doctors/) · [Book a visit](https://clinicon-caresync.onrender.com/appointments/)

ClinicOn CareSync connects appointment booking, reception, consultations and billing in a Django application. Patients can follow a visit from their first appointment request through prescriptions, reports and payment.

## Sign in

Choose the portal that matches your account. Each link opens the live service.

| Portal | Access | What you can do |
| --- | --- | --- |
| Admin | [Sign in](https://clinicon-caresync.onrender.com/admin/login) | Approve doctors, manage accounts and rooms, review billing and reports |
| Doctor | [Sign in](https://clinicon-caresync.onrender.com/doctor/login) | Review the day's queue, update medical records and write prescriptions |
| Staff | [Sign in](https://clinicon-caresync.onrender.com/staff/login) | Check patients in, issue tokens and coordinate hospital operations |
| Patient | [Sign in](https://clinicon-caresync.onrender.com/login) | Track visits, view records and prescriptions, and check invoices |

## Dashboard screenshots

These screenshots use fictional records from the local demonstration. Select an image to see it at full size.

| Admin · Hospital overview | Doctor · Today's appointments |
| --- | --- |
| [![Admin dashboard showing the reception queue, room availability and outstanding balances](docs/screenshots/admin.png)](docs/screenshots/admin.png) | [![Doctor dashboard showing the daily schedule, queue and follow-up tasks](docs/screenshots/doctor.png)](docs/screenshots/doctor.png) |
| **Staff · Reception and tokens** | **Patient · Visits and records** |
| [![Staff reception dashboard showing check-ins, token numbers and queue actions](docs/screenshots/staff.png)](docs/screenshots/staff.png) | [![Patient dashboard showing the next appointment, current token, prescriptions and billing](docs/screenshots/patient.png)](docs/screenshots/patient.png) |

## Run locally

Use Python 3.13 and Git. The following commands use Windows PowerShell.

```powershell
git clone https://github.com/ayush1014-seen/ClinicOn-CareSync.git
Set-Location ClinicOn-CareSync
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Set a unique `SECRET_KEY` in your local `.env`. The example uses SQLite and prints development emails to the terminal. Keep the file private.

```powershell
python manage.py migrate
python manage.py create_clinic_admin
python manage.py runserver
```

Open [localhost](http://127.0.0.1:8000/) or [sign in as administrator](http://127.0.0.1:8000/admin/login). Use `create_clinic_admin` only when setting up the first administrator.

### Explore with sample records

Run `python scripts/client_preview.py` to start a [separate local presentation](http://127.0.0.1:8001/) with all four roles. The launcher creates its own SQLite database and writes private login details to `output/clinic-demo/local-access.txt`. Keep these files on your computer. See the [demo data guide](docs/demo-data.md) for details.

## Project structure

| Location | Responsibility |
| --- | --- |
| [apps/](apps/) | Accounts, doctors, patients, departments, appointments, records, prescriptions, billing and facilities |
| [apps/operations/](apps/operations/) | Reception, notifications, pharmacy, laboratory, blood bank, emergency care, nursing, ambulance and reports |
| [apps/api/](apps/api/) | REST endpoints, serializers and API tests |
| [clinicon_caresync/](clinicon_caresync/) | Django settings, routing, views, forms, scheduling, authentication, mail and PDFs |
| [clinicon_caresync/services/](clinicon_caresync/services/) | Shared account, appointment and authentication logic |
| [frontend/templates/](frontend/templates/) | Public pages, sign-in forms, role dashboards and shared template fragments |
| [frontend/assets/](frontend/assets/) | Stylesheets, browser scripts and favicon |
| [scripts/](scripts/) | Local presentation launcher |
| [docs/](docs/) | [Operations guide](docs/hospital-operations.md), demo setup and screenshots |

## Checks

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

## Deployment

Render serves the Django templates and REST API through Gunicorn. WhiteNoise serves the collected assets. The hosted application uses PostgreSQL through `DATABASE_URL`. Configure the connection and signing secrets in Render. Review the [Render configuration](render.yaml) before deploying.

The build installs dependencies, collects static assets and applies migrations. A Git push only triggers a release when automatic deployment is enabled. Migrations update the schema. They do not upload local records, credentials or attachments. Configure persistent storage for uploaded files and verify email delivery before relying on password resets.

---

Developed by [Ayush Patel](https://github.com/ayush1014-seen).

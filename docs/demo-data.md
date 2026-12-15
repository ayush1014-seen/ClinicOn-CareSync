# ClinicOn demonstration data

The Django management command generates fictional examples for all 28 clinic tables. No patient export or shared password is used. Login events are simulated, reset codes are unusable and expired, and the accounts have no usable passwords. Run create_clinic_admin with the same settings after loading to add a private administrator if needed.

## Separate local database

With CLINIC_DEMO_DATABASE_URL unset, these commands use db/clinic_demo.sqlite3 and output/clinic-demo/media.

```powershell
python manage.py migrate --settings=clinicon_caresync.settings_demo
python manage.py seed_clinic_demo --settings=clinicon_caresync.settings_demo
python manage.py seed_clinic_demo --settings=clinicon_caresync.settings_demo --apply
```

The second command previews the scope. The last command refuses populated clinic tables and wraps the insert in a transaction. It creates 542 rows plus 20 example text attachments. Keep those files with the matching database.

## Hosted demonstration

Use a dedicated empty PostgreSQL database on an isolated demo service. Set CLINIC_DEMO_DATABASE_URL through the host's secret manager. Keep the clinical service and its database separate. Run the commands above once in that environment with persistent storage for the demo media directory. The same demo settings must be used by the demo service to read those files and records. Configure hosts, HTTPS, a private secret key and DEBUG=false for the hosted service. Demo email uses in-memory delivery.

Do not put the seed command in a production build. GitHub pushes carry source code. Collectstatic packages the frontend files and migrate updates the schema. Neither uploads a local database or its attachments.

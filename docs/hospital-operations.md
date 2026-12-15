# Hospital operations

From the project directory run `python manage.py migrate` with the virtual environment active. Run migrations before serving the updated dashboards in each environment. On an empty installation, run `python manage.py create_clinic_admin` once. The command prompts for the first administrator's details and a password of at least 12 characters including letters and digits. It refuses to run when an administrator already exists.

Sign in and choose **Operations** or open [/dashboard/operations/](/dashboard/operations/). Admins and staff have access to all nine sections. Grant these roles only to people authorized to view all operational records and financial reports. Doctors see their assigned queue, emergencies and laboratory orders, tasks they created and their own inbox. Patients see their own tokens and messages.

## Workflows

- **Reception** issues daily tokens for confirmed appointments today or registered walk-ins. Call a patient, start the visit and finish the queue entry. Complete the clinical appointment separately in the existing dashboard. Cancelling or completing an appointment closes an active linked token.
- **Emergency** records arrivals, manually entered priorities, assignments and handover outcomes. It does not contact emergency services.
- **Nursing** assigns work to active staff or admins. The assigned staff member or an admin can record progress and a completion note.
- **Ambulance** records fleet availability, maintenance, dispatches and journeys. Contact crews separately. There is no GPS or dispatch integration.
- **Pharmacy** tracks batches, stock movements, expiry and low stock. Dispensing records one movement per prescription item. Partial fills and repeat fills are unsupported.
- **Laboratory** tracks orders through acceptance and registration of an external report reference.
- **Blood bank** tracks unit registration, reservations, issue and disposal. Clinical validation and authorization remain external.
- **Reports** shows visits, collections, department totals, statuses and service counts. Select up to 366 days and export a CSV.
- **Notifications** shows messages on page load when due. Newly confirmed visits schedule reminders 24 hours ahead or immediately for nearer visits. Future nursing tasks schedule reminders for their due time. No SMS, email or push service is connected to these reminders.

Run `python manage.py test apps.operations` to exercise workflows against the test database. Before live use, review staff access, privacy, retention and clinical processes with the hospital.

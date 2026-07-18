from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = BASE_DIR / 'db' / 'clinicon_caresync.sqlite3'


def create_tables(cursor):
    cursor.executescript(
        '''
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            phone TEXT,
            role TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );


        CREATE TABLE login_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            ip_address TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE password_reset_otps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            code_hash TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE doctor_registration_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL,
            department_id INTEGER NOT NULL,
            specialization TEXT NOT NULL,
            license_no TEXT NOT NULL,
            years_experience INTEGER NOT NULL,
            consultation_fee INTEGER NOT NULL,
            availability TEXT NOT NULL,
            bio TEXT,
            password_hash TEXT NOT NULL,
            status TEXT NOT NULL,
            admin_notes TEXT,
            created_at TEXT NOT NULL,
            processed_at TEXT,
            FOREIGN KEY (department_id) REFERENCES departments(id)
        );

        CREATE TABLE system_settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            setting_key TEXT NOT NULL UNIQUE,
            setting_label TEXT NOT NULL,
            setting_value TEXT,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE departments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT
        );

        CREATE TABLE doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            department_id INTEGER NOT NULL,
            license_no TEXT NOT NULL,
            specialization TEXT NOT NULL,
            years_experience INTEGER NOT NULL,
            bio TEXT,
            consultation_fee INTEGER NOT NULL,
            availability TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (department_id) REFERENCES departments(id)
        );

        CREATE TABLE patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            gender TEXT NOT NULL,
            date_of_birth TEXT NOT NULL,
            blood_group TEXT NOT NULL,
            address TEXT,
            emergency_contact_name TEXT,
            emergency_contact_phone TEXT,
            insurance_provider TEXT,
            insurance_number TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            scheduled_at TEXT NOT NULL,
            status TEXT NOT NULL,
            reason TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id),
            FOREIGN KEY (doctor_id) REFERENCES doctors(id)
        );

        CREATE TABLE medical_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            appointment_id INTEGER,
            diagnosis TEXT NOT NULL,
            symptoms TEXT,
            notes TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id),
            FOREIGN KEY (doctor_id) REFERENCES doctors(id),
            FOREIGN KEY (appointment_id) REFERENCES appointments(id)
        );


        CREATE TABLE record_attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_id INTEGER NOT NULL,
            file_name TEXT NOT NULL,
            file_path TEXT NOT NULL,
            uploaded_at TEXT NOT NULL,
            FOREIGN KEY (record_id) REFERENCES medical_records(id)
        );

        CREATE TABLE prescriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_id INTEGER NOT NULL,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            issued_date TEXT NOT NULL,
            notes TEXT,
            FOREIGN KEY (record_id) REFERENCES medical_records(id),
            FOREIGN KEY (patient_id) REFERENCES patients(id),
            FOREIGN KEY (doctor_id) REFERENCES doctors(id)
        );

        CREATE TABLE prescription_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            prescription_id INTEGER NOT NULL,
            medicine_name TEXT NOT NULL,
            dosage TEXT NOT NULL,
            frequency TEXT NOT NULL,
            duration_days INTEGER NOT NULL,
            instructions TEXT,
            FOREIGN KEY (prescription_id) REFERENCES prescriptions(id)
        );

        CREATE TABLE invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            appointment_id INTEGER,
            total_amount INTEGER NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id),
            FOREIGN KEY (appointment_id) REFERENCES appointments(id)
        );

        CREATE TABLE payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            method TEXT NOT NULL,
            paid_at TEXT NOT NULL,
            reference_no TEXT NOT NULL,
            FOREIGN KEY (invoice_id) REFERENCES invoices(id)
        );

        CREATE TABLE rooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_number TEXT NOT NULL UNIQUE,
            room_type TEXT NOT NULL,
            status TEXT NOT NULL,
            daily_rate INTEGER NOT NULL
        );

        CREATE TABLE admissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            room_id INTEGER NOT NULL,
            admitted_at TEXT NOT NULL,
            discharged_at TEXT,
            reason TEXT,
            status TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id),
            FOREIGN KEY (doctor_id) REFERENCES doctors(id),
            FOREIGN KEY (room_id) REFERENCES rooms(id)
        );
        '''
    )


def seed_data(cursor):
    users = [
        (1, 'Admin Desk', 'admin@gmail.com', '+91-90000-00001', 'admin', 'pbkdf2:sha256:demo', 1, '2026-03-01T09:00:00'),
        (2, 'Dr. Aditi Mehra', 'doctor@gmail.com', '+91-90000-00002', 'doctor', 'pbkdf2:sha256:demo', 1, '2026-03-02T09:15:00'),
        (3, 'Dr. Rohan Kapoor', 'rohan.kapoor@cliniconcare.com', '+91-90000-00003', 'doctor', 'pbkdf2:sha256:demo', 1, '2026-03-02T09:20:00'),
        (4, 'Dr. Niharika Menon', 'niharika.menon@cliniconcare.com', '+91-90000-00004', 'doctor', 'pbkdf2:sha256:demo', 1, '2026-03-02T09:30:00'),
        (5, 'Dr. Devansh Shah', 'devansh.shah@cliniconcare.com', '+91-90000-00005', 'doctor', 'pbkdf2:sha256:demo', 1, '2026-03-03T08:45:00'),
        (6, 'Dr. Isha Trivedi', 'isha.trivedi@cliniconcare.com', '+91-90000-00006', 'doctor', 'pbkdf2:sha256:demo', 1, '2026-03-03T09:10:00'),
        (7, 'Dr. Priyank Patel', 'priyank.patel@cliniconcare.com', '+91-90000-00007', 'doctor', 'pbkdf2:sha256:demo', 1, '2026-03-03T09:20:00'),
        (8, 'Dr. Kavya Bhatt', 'kavya.bhatt@cliniconcare.com', '+91-90000-00008', 'doctor', 'pbkdf2:sha256:demo', 1, '2026-03-03T09:35:00'),
        (9, 'Nurse Meera', 'meera@cliniconcare.com', '+91-90000-00009', 'staff', 'pbkdf2:sha256:demo', 1, '2026-03-03T10:00:00'),
        (10, 'Rahul Verma', 'Patient@gmail.com', '+91-90000-10001', 'patient', 'pbkdf2:sha256:demo', 1, '2026-03-05T10:00:00'),
        (11, 'Priya Shah', 'priya.shah@example.com', '+91-90000-10002', 'patient', 'pbkdf2:sha256:demo', 1, '2026-03-06T10:30:00'),
        (12, 'Aarav Iyer', 'aarav.iyer@example.com', '+91-90000-10003', 'patient', 'pbkdf2:sha256:demo', 1, '2026-03-06T11:00:00'),
        (13, 'Nisha Gupta', 'nisha.gupta@example.com', '+91-90000-10004', 'patient', 'pbkdf2:sha256:demo', 1, '2026-03-07T09:10:00'),
        (14, 'Om Patel', 'om.patel@example.com', '+91-90000-10005', 'patient', 'pbkdf2:sha256:demo', 1, '2026-03-07T09:25:00'),
        (15, 'Sneha Joshi', 'sneha.joshi@example.com', '+91-90000-10006', 'patient', 'pbkdf2:sha256:demo', 1, '2026-03-07T10:10:00'),
        (16, 'Manan Desai', 'manan.desai@example.com', '+91-90000-10007', 'patient', 'pbkdf2:sha256:demo', 1, '2026-03-07T10:40:00'),
    ]
    cursor.executemany(
        '''
        INSERT INTO users (id, username, email, phone, role, password_hash, is_active, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        users,
    )

    departments = [
        (1, 'Cardiology', 'Cardiac OPD, non-invasive diagnostics, and interventional heart care.'),
        (2, 'Orthopedics', 'Joint replacement, trauma support, and mobility restoration services.'),
        (3, 'Pediatrics', 'Child wellness, newborn support, vaccination, and developmental care.'),
        (4, 'Neurology', 'Stroke, epilepsy, headache, and neurocritical care consultation.'),
        (5, 'Obstetrics & Gynecology', 'Women health, maternity planning, and high-risk pregnancy support.'),
        (6, 'Pulmonology', 'Respiratory disease management, critical care, and sleep-related evaluation.'),
        (7, 'Gastroenterology', 'Digestive health, endoscopy, liver care, and long-term gut disorder follow-up.'),
        (8, 'Dermatology', 'Skin, hair, allergy, and cosmetic dermatology consultation.'),
        (9, 'ENT', 'Ear, nose, throat, sinus, and voice-related specialty support.'),
        (10, 'General Medicine', 'Adult preventive, chronic disease, and fever clinic coordination.'),
    ]
    cursor.executemany(
        '''
        INSERT INTO departments (id, name, description)
        VALUES (?, ?, ?)
        ''',
        departments,
    )

    doctors = [
        (1, 2, 1, 'MED-CA-2101', 'Interventional Cardiology', 12, 'Focus on angiography pathways, chest pain evaluation, and long-term cardiac risk reduction.', 900, 'Mon-Sat 09:00-17:00'),
        (2, 3, 2, 'MED-OR-1987', 'Joint Replacement & Sports Injury', 10, 'Leads orthopedic clinics for knee, hip, ligament injury, and post-trauma mobility planning.', 850, 'Mon-Sat 10:00-18:00'),
        (3, 4, 3, 'MED-PE-2233', 'Neonatology & Child Development', 8, 'Supports newborn, infant, vaccination, and pediatric follow-up journeys for families.', 700, 'Tue-Sun 09:30-16:30'),
        (4, 5, 4, 'MED-NE-2418', 'Stroke & Neurocritical Care', 11, 'Handles stroke response, headache clinics, neuro follow-up, and inpatient neurological review.', 950, 'Mon-Fri 11:00-18:30'),
        (5, 6, 5, 'MED-GY-2510', 'High-Risk Pregnancy & Laparoscopy', 9, 'Combines antenatal, gynecology, and minimally invasive women care programs.', 800, 'Mon-Sat 09:30-17:30'),
        (6, 7, 6, 'MED-PU-2677', 'Critical Respiratory Care', 13, 'Manages asthma, COPD, ICU respiratory pathways, and monitored pulmonary consultation.', 900, 'Mon-Sat 08:30-16:00'),
        (7, 8, 7, 'MED-GA-2789', 'Endoscopy & Liver Care', 10, 'Leads gastro and liver clinics with structured diagnostic and long-term digestive care planning.', 850, 'Tue-Sun 10:00-17:00'),
    ]
    cursor.executemany(
        '''
        INSERT INTO doctors (id, user_id, department_id, license_no, specialization, years_experience, bio, consultation_fee, availability)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        doctors,
    )

    patients = [
        (1, 10, 'Male', '1990-05-12', 'O+', '12 Lake View, Gandhinagar', 'Sonia Verma', '+91-90000-20001', 'Star Health', 'STAR-8812'),
        (2, 11, 'Female', '1987-11-02', 'A-', '221 Green Park, Gandhinagar', 'Mahesh Shah', '+91-90000-20002', 'HDFC Ergo', 'HDFC-5521'),
        (3, 12, 'Male', '2010-08-19', 'B+', '8 Sunrise Apartments, Gandhinagar', 'Kiran Iyer', '+91-90000-20003', 'ICICI Lombard', 'ICICI-7782'),
        (4, 13, 'Female', '1995-02-23', 'AB+', '77 River Lane, Gandhinagar', 'Rohit Gupta', '+91-90000-20004', 'Reliance Health', 'REL-3312'),
        (5, 14, 'Male', '1978-07-30', 'O-', '19 Hill Road, Gandhinagar', 'Neha Patel', '+91-90000-20005', 'Max Bupa', 'MAX-4401'),
        (6, 15, 'Female', '1992-04-14', 'A+', '44 Infocity Homes, Gandhinagar', 'Harsh Joshi', '+91-90000-20006', 'Care Insurance', 'CARE-2281'),
        (7, 16, 'Male', '1985-09-25', 'B-', '18 Raysan Residency, Gandhinagar', 'Mira Desai', '+91-90000-20007', 'Aditya Birla', 'AB-7712'),
    ]
    cursor.executemany(
        '''
        INSERT INTO patients (id, user_id, gender, date_of_birth, blood_group, address, emergency_contact_name, emergency_contact_phone, insurance_provider, insurance_number)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        patients,
    )

    appointments = [
        (1, 1, 1, '2026-03-18T10:00:00', 'completed', 'Chest discomfort and fatigue', '2026-03-15T09:00:00'),
        (2, 2, 2, '2026-03-18T11:30:00', 'completed', 'Knee pain after long walks', '2026-03-15T09:20:00'),
        (3, 3, 3, '2026-03-18T12:30:00', 'pending', 'Routine pediatric checkup', '2026-03-16T10:05:00'),
        (4, 4, 1, '2026-03-19T09:00:00', 'confirmed', 'Follow-up for blood pressure', '2026-03-16T12:00:00'),
        (5, 5, 2, '2026-03-19T14:00:00', 'cancelled', 'Hip mobility consultation', '2026-03-17T10:30:00'),
        (6, 1, 3, '2026-03-20T16:00:00', 'pending', 'Pediatric diet consultation for child', '2026-03-17T13:40:00'),
        (7, 6, 5, '2026-03-21T09:45:00', 'pending', 'High-risk pregnancy review and ultrasound planning', '2026-03-18T09:15:00'),
        (8, 7, 6, '2026-03-21T11:15:00', 'confirmed', 'Persistent cough and breathing difficulty', '2026-03-18T10:20:00'),
        (9, 2, 7, '2026-03-22T13:00:00', 'pending', 'Upper abdominal pain and digestion issues', '2026-03-18T11:25:00'),
    ]
    cursor.executemany(
        '''
        INSERT INTO appointments (id, patient_id, doctor_id, scheduled_at, status, reason, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ''',
        appointments,
    )

    records = [
        (1, 1, 1, 1, 'Mild hypertension', 'Chest discomfort, fatigue', 'Lifestyle changes and salt reduction advised.', '2026-03-18T10:45:00'),
        (2, 2, 2, 2, 'Knee osteoarthritis', 'Pain and stiffness', 'Physiotherapy and NSAIDs recommended.', '2026-03-18T12:10:00'),
        (3, 6, 5, 7, 'High-risk pregnancy monitoring', 'Blood pressure fluctuation, fatigue', 'Scheduled close follow-up and nutrition guidance.', '2026-03-21T10:20:00'),
        (4, 7, 6, 8, 'Acute bronchitis with wheeze', 'Persistent cough and breathing difficulty', 'Nebulisation and inhaler support advised.', '2026-03-21T12:00:00'),
        (5, 2, 7, 9, 'Acid peptic irritation', 'Upper abdominal pain and reflux', 'Diet correction and endoscopy review planned.', '2026-03-22T14:10:00'),
        (6, 4, 1, 4, 'Stage 1 hypertension follow-up', 'Headache and raised blood pressure', 'Medication adjusted and lab review requested.', '2026-03-19T09:40:00'),
    ]
    cursor.executemany(
        '''
        INSERT INTO medical_records (id, patient_id, doctor_id, appointment_id, diagnosis, symptoms, notes, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        records,
    )

    prescriptions = [
        (1, 1, 1, 1, '2026-03-18', 'Monitor blood pressure weekly.'),
        (2, 2, 2, 2, '2026-03-18', 'Continue physiotherapy exercises.'),
        (3, 3, 6, 5, '2026-03-21', 'Daily supplements and rest advised.'),
        (4, 4, 7, 6, '2026-03-21', 'Steam inhalation and hydration advised.'),
        (5, 5, 2, 7, '2026-03-22', 'Acid control medicines added for 10 days.'),
        (6, 6, 4, 1, '2026-03-19', 'Blood pressure medication adjusted after review.'),
    ]
    cursor.executemany(
        '''
        INSERT INTO prescriptions (id, record_id, patient_id, doctor_id, issued_date, notes)
        VALUES (?, ?, ?, ?, ?, ?)
        ''',
        prescriptions,
    )

    prescription_items = [
        (1, 1, 'Amlodipine 5mg', '5 mg', 'Once daily', 30, 'Take after breakfast.'),
        (2, 1, 'Atorvastatin 10mg', '10 mg', 'Once nightly', 30, 'Take with water.'),
        (3, 2, 'Ibuprofen 400mg', '400 mg', 'Twice daily', 7, 'Take after meals.'),
        (4, 2, 'Calcium + D', '1 tablet', 'Once daily', 30, 'Take in the morning.'),
        (5, 3, 'Prenatal Multivitamin', '1 tablet', 'Once daily', 45, 'Continue with hydration and meals.'),
        (6, 3, 'Iron Supplement', '1 tablet', 'Once nightly', 45, 'Take after dinner.'),
        (7, 4, 'Budesonide Inhaler', '2 puffs', 'Twice daily', 10, 'Use spacer after nebulisation.'),
        (8, 4, 'Levocetirizine', '5 mg', 'Once nightly', 5, 'Avoid dusty exposure.'),
        (9, 5, 'Pantoprazole', '40 mg', 'Once daily', 10, 'Take before breakfast.'),
        (10, 5, 'Antacid Suspension', '10 ml', 'Twice daily', 7, 'Take after meals.'),
        (11, 6, 'Telmisartan', '40 mg', 'Once daily', 30, 'Take at the same time daily.'),
        (12, 6, 'Low Salt Diet Plan', 'NA', 'Daily', 30, 'Follow the diet sheet shared during review.'),
    ]
    cursor.executemany(
        '''
        INSERT INTO prescription_items (id, prescription_id, medicine_name, dosage, frequency, duration_days, instructions)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ''',
        prescription_items,
    )

    invoices = [
        (1, 1, 1, 1800, 'paid', '2026-03-18T11:00:00'),
        (2, 2, 2, 1500, 'partial', '2026-03-18T12:15:00'),
        (3, 1, 6, 700, 'unpaid', '2026-03-17T14:00:00'),
        (4, 6, 7, 2100, 'unpaid', '2026-03-21T10:30:00'),
        (5, 7, 8, 1900, 'paid', '2026-03-21T12:10:00'),
        (6, 4, 4, 1600, 'partial', '2026-03-19T10:00:00'),
    ]
    cursor.executemany(
        '''
        INSERT INTO invoices (id, patient_id, appointment_id, total_amount, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ''',
        invoices,
    )

    payments = [
        (1, 1, 1800, 'UPI', '2026-03-18T11:05:00', 'UPI-CLIN-1801'),
        (2, 2, 1000, 'Card', '2026-03-18T12:20:00', 'CARD-CLIN-1502'),
        (3, 4, 900, 'Cash', '2026-03-21T10:45:00', 'CASH-CLIN-2104'),
        (4, 5, 1900, 'UPI', '2026-03-21T12:15:00', 'UPI-CLIN-1905'),
        (5, 6, 800, 'Net Banking', '2026-03-19T10:12:00', 'NET-CLIN-1606'),
        (6, 2, 500, 'Cash', '2026-03-19T09:00:00', 'CASH-CLIN-0502'),
    ]
    cursor.executemany(
        '''
        INSERT INTO payments (id, invoice_id, amount, method, paid_at, reference_no)
        VALUES (?, ?, ?, ?, ?, ?)
        ''',
        payments,
    )

    rooms = [
        (1, '101A', 'General Ward', 'available', 1800),
        (2, '202B', 'ICU', 'occupied', 5500),
        (3, '303C', 'Deluxe', 'available', 3400),
        (4, '404D', 'Emergency Observation', 'maintenance', 2800),
        (5, '505E', 'NICU', 'occupied', 6200),
        (6, '606F', 'Twin Sharing', 'available', 2600),
        (7, '707G', 'Suite', 'available', 7800),
        (8, '808H', 'PICU', 'occupied', 5900),
    ]
    cursor.executemany(
        '''
        INSERT INTO rooms (id, room_number, room_type, status, daily_rate)
        VALUES (?, ?, ?, ?, ?)
        ''',
        rooms,
    )

    admissions = [
        (1, 5, 2, 2, '2026-03-17T18:30:00', None, 'Post-op monitoring', 'admitted'),
        (2, 4, 1, 3, '2026-03-10T09:00:00', '2026-03-12T16:00:00', 'Observation for hypertension', 'discharged'),
        (3, 6, 5, 5, '2026-03-18T19:30:00', None, 'High-risk pregnancy observation', 'admitted'),
        (4, 7, 6, 8, '2026-03-21T14:15:00', None, 'Respiratory monitoring', 'admitted'),
        (5, 2, 7, 7, '2026-03-15T11:30:00', '2026-03-17T10:00:00', 'GI observation and fluids', 'discharged'),
        (6, 1, 1, 6, '2026-03-19T16:40:00', None, 'Cardiac observation', 'admitted'),
    ]
    cursor.executemany(
        '''
        INSERT INTO admissions (id, patient_id, doctor_id, room_id, admitted_at, discharged_at, reason, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        admissions,
    )

    login_events = [
        (1, 1, 'login', '127.0.0.1', '2026-03-25T08:10:00'),
        (2, 2, 'login', '127.0.0.1', '2026-03-25T08:22:00'),
        (3, 10, 'login', '127.0.0.1', '2026-03-25T09:05:00'),
        (4, 10, 'logout', '127.0.0.1', '2026-03-25T09:55:00'),
        (5, 6, 'login', '127.0.0.1', '2026-03-25T10:10:00'),
        (6, 11, 'login', '127.0.0.1', '2026-03-25T10:32:00'),
    ]
    cursor.executemany(
        '''
        INSERT INTO login_events (id, user_id, event_type, ip_address, created_at)
        VALUES (?, ?, ?, ?, ?)
        ''',
        login_events,
    )

    doctor_requests = [
        (1, 'Dr. Neel Shah', 'neel.shah@cliniconcare.com', '+91-90000-50001', 1, 'Preventive Cardiology', 'MED-CA-2991', 7, 850, 'Mon-Fri 10:00-16:00', 'Focused on OPD continuity, preventive cardiac review, and long-term patient counselling.', 'pbkdf2:sha256:demo', 'pending', '', '2026-03-24T11:15:00', None),
        (2, 'Dr. Krupa Rana', 'krupa.rana@cliniconcare.com', '+91-90000-50002', 3, 'Pediatric Emergency Care', 'MED-PE-3002', 6, 750, 'Mon-Sat 09:00-15:00', 'Handles paediatric emergency and vaccination follow-up clinics.', 'pbkdf2:sha256:demo', 'approved', 'Approved for OPD coverage.', '2026-03-20T09:10:00', '2026-03-22T10:05:00'),
        (3, 'Dr. Mitesh Vora', 'mitesh.vora@cliniconcare.com', '+91-90000-50003', 4, 'Headache Medicine', 'MED-NE-3003', 5, 900, 'Tue-Sat 11:00-18:00', 'Focus on headache clinics and neuro follow-up.', 'pbkdf2:sha256:demo', 'rejected', 'Incomplete documents submitted.', '2026-03-18T14:15:00', '2026-03-19T09:00:00'),
        (4, 'Dr. Heena Soni', 'heena.soni@cliniconcare.com', '+91-90000-50004', 5, 'Maternal Medicine', 'MED-GY-3004', 8, 820, 'Mon-Fri 09:30-16:30', 'Supports antenatal review and high-risk pregnancy care.', 'pbkdf2:sha256:demo', 'pending', '', '2026-03-23T12:45:00', None),
        (5, 'Dr. Viral Modi', 'viral.modi@cliniconcare.com', '+91-90000-50005', 6, 'Sleep and Lung Care', 'MED-PU-3005', 9, 880, 'Mon-Sat 08:00-14:00', 'Reviews asthma, COPD, and sleep-related breathing issues.', 'pbkdf2:sha256:demo', 'approved', 'Approved for pulmonary clinic support.', '2026-03-17T10:20:00', '2026-03-18T16:00:00'),
        (6, 'Dr. Riddhi Pathak', 'riddhi.pathak@cliniconcare.com', '+91-90000-50006', 8, 'Clinical Dermatology', 'MED-DE-3006', 4, 700, 'Wed-Mon 10:00-17:00', 'Covers outpatient dermatology and skin allergy review.', 'pbkdf2:sha256:demo', 'pending', '', '2026-03-24T15:05:00', None),
    ]
    cursor.executemany(
        '''
        INSERT INTO doctor_registration_requests (
            id, full_name, email, phone, department_id, specialization, license_no,
            years_experience, consultation_fee, availability, bio, password_hash,
            status, admin_notes, created_at, processed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        doctor_requests,
    )

    system_settings = [
        (1, 'hospital_name', 'Hospital Name', 'ClinicOn CareSync', '2026-03-25T08:00:00'),
        (2, 'hospital_tagline', 'Homepage Tagline', 'Integrated Hospital Command Centre', '2026-03-25T08:00:00'),
        (3, 'hospital_address', 'Hospital Address', 'Sector 21, Gandhinagar, Gujarat', '2026-03-25T08:00:00'),
        (4, 'support_email', 'Support Email', 'care@cliniconcare.com', '2026-03-25T08:00:00'),
        (5, 'support_phone', 'Support Phone', '+91-79-4000-1200', '2026-03-25T08:00:00'),
        (6, 'emergency_phone', 'Emergency Phone', '+91-79-4000-1299', '2026-03-25T08:00:00'),
        (7, 'appointment_slot_minutes', 'Appointment Slot Minutes', '30', '2026-03-25T08:00:00'),
        (8, 'booking_lead_minutes', 'Minimum Booking Lead Minutes', '30', '2026-03-25T08:00:00'),
    ]
    cursor.executemany(
        '''
        INSERT INTO system_settings (id, setting_key, setting_label, setting_value, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ''',
        system_settings,
    )


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('PRAGMA foreign_keys = ON;')

    create_tables(cursor)
    seed_data(cursor)

    conn.commit()
    conn.close()
    print(f'Database created at {DB_PATH}')


if __name__ == '__main__':
    main()

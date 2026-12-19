#!/usr/bin/env python3
"""
NexQ Database Seeder
Populates demo accounts (CUSTOMER, OWNER, STAFF), 25 service sectors, 28 venues across Hyderabad,
queues, counters, active live tickets (GREEN/AMBER/RED crowd examples) with valid HMAC-SHA256 QR passes,
rewards, and 50 synthetic historical service logs per queue for local ML training.

Usage:
    python scripts/seed.py [--reset]
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import random
import secrets
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
import psycopg
from psycopg.rows import dict_row
from pwdlib import PasswordHash

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

NAMESPACE = uuid.UUID("7a4c9f82-1e34-4b90-9f12-000000000001")
password_hasher = PasswordHash.recommended()


def det_uuid(key: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, key)


def sign_qr_token(
    subject_id: str,
    queue_id: uuid.UUID,
    expires_at: datetime,
    secret_key: str,
) -> tuple[str, str]:
    nonce = secrets.token_hex(8)
    expires_ts = int(expires_at.timestamp())
    payload = f"{subject_id}|{queue_id}|{expires_ts}|{nonce}"
    sig = hmac.new(
        secret_key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    token = f"NEXQ.{subject_id}.{queue_id}.{expires_ts}.{nonce}.{sig}"
    return token, nonce


SECTORS_SPEC = [
    ("HOSPITAL", "Hospitals & Clinics", 6.0),
    ("BANK", "Banks & Financial", 5.5),
    ("RETAIL", "Retail & Supermarkets", 4.0),
    ("TECH", "Tech Support & Repair", 10.0),
    ("DIAGNOSTICS", "Diagnostics & Labs", 5.0),
    ("PHARMACY", "Pharmacy & Dispensary", 3.5),
    ("DENTAL", "Dental Care", 12.0),
    ("OPTICAL", "Optical & Eye Care", 7.0),
    ("SALON", "Salons & Grooming", 15.0),
    ("GOVERNMENT", "Citizen Seva / Gov", 8.0),
    ("PASSPORT", "Passport & Visa Seva", 9.0),
    ("UNIVERSITY", "University Admin", 6.0),
    ("TELECOM", "Telecom & SIM Care", 5.0),
    ("INSURANCE", "Insurance & Claims", 10.0),
    ("AUTO_SERVICE", "Auto & EV Service", 14.0),
    ("POSTAL", "Postal & Courier", 4.0),
    ("UTILITIES", "Utilities & Billing", 5.5),
    ("TAX_OFFICE", "Tax & Accounting", 11.0),
    ("LEGAL", "Legal & Notary", 12.0),
    ("REAL_ESTATE", "Property Registration", 15.0),
    ("TRAVEL", "Travel & Ticketing", 6.0),
    ("RESTAURANT", "Dining & Pickup", 8.0),
    ("FITNESS", "Fitness & Wellness", 7.0),
    ("PET_CARE", "Veterinary & Pet Care", 10.0),
    ("COWORKING", "Coworking Check-In", 3.0),
]


def seed_database(reset: bool = False) -> None:
    database_url = os.getenv(
        "DATABASE_URL",
        "postgresql://nexq:nexq_secret_pass@localhost:5433/nexq",
    )
    secret_key = os.getenv(
        "SECRET_KEY",
        "nexq-dev-secret-key-please-rotate-in-production-2026-abcdef123456",
    )

    demo_password_hash = password_hasher.hash("Password123!")
    rng = random.Random(42)
    now = datetime.now(timezone.utc)

    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            if reset:
                cur.execute(
                    """
                    TRUNCATE TABLE
                        qr_verification_audit,
                        qr_checkin_passes,
                        service_logs_and_feedback,
                        per_queue_regression_models,
                        reward_redemptions,
                        rewards,
                        appointments,
                        queue_tickets,
                        counters,
                        staff,
                        queues,
                        businesses,
                        sectors,
                        customer_profiles,
                        users
                    RESTART IDENTITY CASCADE;
                    """
                )

            # ------------------------------------------------------------------
            # 0. Sectors (25 built-in sectors; extensible dynamically via UI)
            # ------------------------------------------------------------------
            for code, display_name, default_mins in SECTORS_SPEC:
                cur.execute(
                    """
                    INSERT INTO sectors (sector_code, display_name, default_service_mins, is_custom)
                    VALUES (%s, %s, %s, FALSE)
                    ON CONFLICT (sector_code) DO UPDATE SET
                        display_name = EXCLUDED.display_name,
                        default_service_mins = EXCLUDED.default_service_mins;
                    """,
                    (code, display_name, default_mins),
                )

            # ------------------------------------------------------------------
            # 1. Users & Customer Profiles
            # ------------------------------------------------------------------
            users_spec = [
                ("customer@nexq.app", "Aarav Sharma", "+919800000001", "CUSTOMER", "EN"),
                ("priya@nexq.app", "Priya Reddy", "+919800000002", "CUSTOMER", "TE"),
                ("rahul@nexq.app", "Rahul Verma", "+919800000003", "CUSTOMER", "HI"),
                ("owner@nexq.app", "Dr. Vikram Rao", "+919800000101", "OWNER", "EN"),
                ("owner2@nexq.app", "Meera Nair", "+919800000102", "OWNER", "EN"),
                ("staff@nexq.app", "Sneha Kapoor", "+919800000201", "STAFF", "EN"),
                ("staff.bank@nexq.app", "Kiran Kumar", "+919800000202", "STAFF", "EN"),
                ("staff.retail@nexq.app", "Ananya Das", "+919800000203", "STAFF", "EN"),
                ("staff.tech@nexq.app", "Rohan Mehta", "+919800000204", "STAFF", "EN"),
            ]
            for idx in range(1, 16):
                users_spec.append(
                    (
                        f"cust{idx:02d}@nexq.app",
                        f"Visitor {idx:02d}",
                        f"+91981111{idx:04d}",
                        "CUSTOMER",
                        "EN",
                    )
                )

            user_ids: dict[str, uuid.UUID] = {}
            customer_ids: dict[str, uuid.UUID] = {}

            for email, name, phone, role, lang in users_spec:
                uid = det_uuid(f"user:{email}")
                cur.execute(
                    """
                    INSERT INTO users (user_id, name, phone, email, password_hash, role, language)
                    VALUES (%s, %s, %s, %s, %s, %s::user_role, %s::ui_language)
                    ON CONFLICT (email) DO UPDATE SET
                        name = EXCLUDED.name,
                        role = EXCLUDED.role
                    RETURNING user_id;
                    """,
                    (uid, name, phone, email, demo_password_hash, role, lang),
                )
                uid = cur.fetchone()["user_id"]
                user_ids[email] = uid

                if role == "CUSTOMER":
                    cid = det_uuid(f"cust:{email}")
                    if email == "customer@nexq.app":
                        streak, pts, badges = 4, 120, ["Early Bird", "Queue Pro"]
                    elif email == "priya@nexq.app":
                        streak, pts, badges = 2, 60, ["Early Bird"]
                    elif email == "rahul@nexq.app":
                        streak, pts, badges = 1, 30, []
                    else:
                        streak, pts, badges = rng.randint(0, 3), rng.randint(10, 90), []

                    cur.execute(
                        """
                        INSERT INTO customer_profiles
                            (customer_id, user_id, on_time_streak, loyalty_points, badges, preferences)
                        VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb)
                        ON CONFLICT (user_id) DO NOTHING
                        RETURNING customer_id;
                        """,
                        (
                            cid,
                            uid,
                            streak,
                            pts,
                            json.dumps(badges),
                            json.dumps({"audio_chime": True}),
                        ),
                    )
                    row = cur.fetchone()
                    if row is None:
                        cur.execute(
                            "SELECT customer_id FROM customer_profiles WHERE user_id = %s",
                            (uid,),
                        )
                        row = cur.fetchone()
                    customer_ids[email] = row["customer_id"]

            # ------------------------------------------------------------------
            # 2. Businesses (28 venues across 25 sectors around Hyderabad)
            # ------------------------------------------------------------------
            businesses_spec = [
                # Original 4 primary venues (owned by owner@nexq.app)
                {
                    "key": "apollo_care",
                    "owner": "owner@nexq.app",
                    "name": "Apollo Care Clinic & Diagnostics",
                    "category": "HOSPITAL",
                    "address": "Road No. 12, Banjara Hills, Hyderabad",
                    "lat": 17.3920,
                    "lng": 78.4895,
                    "hours": "08:00 - 21:00",
                },
                {
                    "key": "state_metro_bank",
                    "owner": "owner@nexq.app",
                    "name": "State Metro Bank — Jubilee Branch",
                    "category": "BANK",
                    "address": "Plot 44, Jubilee Hills Checkpost, Hyderabad",
                    "lat": 17.4050,
                    "lng": 78.4750,
                    "hours": "09:30 - 16:30",
                },
                {
                    "key": "freshmart_express",
                    "owner": "owner@nexq.app",
                    "name": "FreshMart Express Superstore",
                    "category": "RETAIL",
                    "address": "Himayatnagar Main Rd, Hyderabad",
                    "lat": 17.3760,
                    "lng": 78.4980,
                    "hours": "07:00 - 23:00",
                },
                {
                    "key": "ifix_tech",
                    "owner": "owner@nexq.app",
                    "name": "iFix Authorized Tech Care",
                    "category": "TECH",
                    "address": "Begumpet Lifestyle Arcade, Hyderabad",
                    "lat": 17.4150,
                    "lng": 78.4920,
                    "hours": "10:00 - 20:00",
                },
                # Secondary venues for core 4 sectors + 21 additional sectors (27 within 15 km + 1 at ~24 km)
                {
                    "key": "carewell_hospital",
                    "owner": "owner2@nexq.app",
                    "name": "CareWell Multispecialty Hospital",
                    "category": "HOSPITAL",
                    "address": "Somajiguda Circle, Hyderabad",
                    "lat": 17.4250,
                    "lng": 78.4600,
                    "hours": "00:00 - 23:59",
                },
                {
                    "key": "deccan_bank",
                    "owner": "owner2@nexq.app",
                    "name": "Deccan Urban Co-op Bank",
                    "category": "BANK",
                    "address": "Abids Station Road, Hyderabad",
                    "lat": 17.3620,
                    "lng": 78.4720,
                    "hours": "10:00 - 17:00",
                },
                {
                    "key": "megamart_retail",
                    "owner": "owner2@nexq.app",
                    "name": "Reliance Digital MegaMart",
                    "category": "RETAIL",
                    "address": "Tarnaka X Roads, Hyderabad",
                    "lat": 17.3990,
                    "lng": 78.5120,
                    "hours": "10:00 - 22:00",
                },
                {
                    "key": "vijaya_diagnostics",
                    "owner": "owner@nexq.app",
                    "name": "Vijaya Diagnostics & Blood Lab",
                    "category": "DIAGNOSTICS",
                    "address": "Narayanguda Main Rd, Hyderabad",
                    "lat": 17.3955,
                    "lng": 78.4928,
                    "hours": "06:30 - 20:30",
                },
                {
                    "key": "medplus_pharmacy",
                    "owner": "owner@nexq.app",
                    "name": "MedPlus 24x7 Express Pharmacy",
                    "category": "PHARMACY",
                    "address": "Panjagutta X Roads, Hyderabad",
                    "lat": 17.4240,
                    "lng": 78.4510,
                    "hours": "00:00 - 23:59",
                },
                {
                    "key": "clove_dental",
                    "owner": "owner2@nexq.app",
                    "name": "Clove Dental & Orthodontics",
                    "category": "DENTAL",
                    "address": "Ameerpet Metro Plaza, Hyderabad",
                    "lat": 17.4375,
                    "lng": 78.4480,
                    "hours": "09:30 - 20:30",
                },
                {
                    "key": "lenskart_optical",
                    "owner": "owner2@nexq.app",
                    "name": "VisionPlus Optical & Eye Clinic",
                    "category": "OPTICAL",
                    "address": "Secunderabad MG Road, Hyderabad",
                    "lat": 17.4399,
                    "lng": 78.4983,
                    "hours": "10:00 - 21:30",
                },
                {
                    "key": "lakme_salon",
                    "owner": "owner@nexq.app",
                    "name": "UrbanStyle Salon & Grooming Studio",
                    "category": "SALON",
                    "address": "Road No. 36, Jubilee Hills, Hyderabad",
                    "lat": 17.4310,
                    "lng": 78.4090,
                    "hours": "10:00 - 21:00",
                },
                {
                    "key": "meeseva_gov",
                    "owner": "owner2@nexq.app",
                    "name": "MeeSeva Citizen Services Hub",
                    "category": "GOVERNMENT",
                    "address": "Khairatabad Secretariat Rd, Hyderabad",
                    "lat": 17.4105,
                    "lng": 78.4615,
                    "hours": "09:30 - 17:30",
                },
                {
                    "key": "passport_seva",
                    "owner": "owner2@nexq.app",
                    "name": "Regional Passport Seva Kendra",
                    "category": "PASSPORT",
                    "address": "Begumpet Kundanbagh, Hyderabad",
                    "lat": 17.4388,
                    "lng": 78.4622,
                    "hours": "09:00 - 17:00",
                },
                {
                    "key": "osmania_univ",
                    "owner": "owner2@nexq.app",
                    "name": "OU Student Academic & Exam Cell",
                    "category": "UNIVERSITY",
                    "address": "Osmania University Campus, Hyderabad",
                    "lat": 17.4135,
                    "lng": 78.5280,
                    "hours": "10:00 - 17:00",
                },
                {
                    "key": "airtel_telecom",
                    "owner": "owner@nexq.app",
                    "name": "Airtel Xstream & SIM Store",
                    "category": "TELECOM",
                    "address": "Kachiguda Station Rd, Hyderabad",
                    "lat": 17.3868,
                    "lng": 78.4955,
                    "hours": "10:00 - 20:30",
                },
                {
                    "key": "hdfc_insurance",
                    "owner": "owner2@nexq.app",
                    "name": "HDFC Ergo Claims & Policy Desk",
                    "category": "INSURANCE",
                    "address": "Basheerbagh Liberty Square, Hyderabad",
                    "lat": 17.4020,
                    "lng": 78.4778,
                    "hours": "09:30 - 18:00",
                },
                {
                    "key": "hyundai_auto",
                    "owner": "owner2@nexq.app",
                    "name": "Deccan EV & Auto Express Service",
                    "category": "AUTO_SERVICE",
                    "address": "Sanathnagar Industrial Estate, Hyderabad",
                    "lat": 17.4560,
                    "lng": 78.4420,
                    "hours": "08:30 - 19:00",
                },
                {
                    "key": "india_post",
                    "owner": "owner2@nexq.app",
                    "name": "Hyderabad GPO SpeedPost & Parcel",
                    "category": "POSTAL",
                    "address": "Abids GPO Junction, Hyderabad",
                    "lat": 17.3889,
                    "lng": 78.4765,
                    "hours": "09:00 - 18:00",
                },
                {
                    "key": "tsspdcl_utilities",
                    "owner": "owner2@nexq.app",
                    "name": "TSSPDCL & Water Utility Helpdesk",
                    "category": "UTILITIES",
                    "address": "Mint Compound, Khairatabad, Hyderabad",
                    "lat": 17.4070,
                    "lng": 78.4650,
                    "hours": "09:30 - 17:00",
                },
                {
                    "key": "gst_tax_office",
                    "owner": "owner2@nexq.app",
                    "name": "Aayakar Bhavan Tax Filing Center",
                    "category": "TAX_OFFICE",
                    "address": "Basheerbagh Central Ave, Hyderabad",
                    "lat": 17.3992,
                    "lng": 78.4748,
                    "hours": "10:00 - 17:30",
                },
                {
                    "key": "nampally_legal",
                    "owner": "owner2@nexq.app",
                    "name": "Metro Notary & Legal Affidavit Desk",
                    "category": "LEGAL",
                    "address": "Nampally Exhibition Rd, Hyderabad",
                    "lat": 17.3860,
                    "lng": 78.4670,
                    "hours": "10:00 - 18:00",
                },
                {
                    "key": "subregistrar_realestate",
                    "owner": "owner2@nexq.app",
                    "name": "Banjara Sub-Registrar & Property Desk",
                    "category": "REAL_ESTATE",
                    "address": "Erragadda Main Rd, Hyderabad",
                    "lat": 17.4520,
                    "lng": 78.4310,
                    "hours": "10:00 - 17:00",
                },
                {
                    "key": "tsrtc_travel",
                    "owner": "owner2@nexq.app",
                    "name": "Metro Travel & Reservation Counter",
                    "category": "TRAVEL",
                    "address": "MGBS Imlibun Terminal, Hyderabad",
                    "lat": 17.3782,
                    "lng": 78.4812,
                    "hours": "06:00 - 22:00",
                },
                {
                    "key": "paradise_restaurant",
                    "owner": "owner@nexq.app",
                    "name": "SpiceRoute Kitchen & Pickup Lounge",
                    "category": "RESTAURANT",
                    "address": "Secunderabad Paradise Circle, Hyderabad",
                    "lat": 17.4418,
                    "lng": 78.4875,
                    "hours": "11:00 - 23:30",
                },
                {
                    "key": "cultfit_fitness",
                    "owner": "owner2@nexq.app",
                    "name": "PulseFit Assessment & Wellness Hub",
                    "category": "FITNESS",
                    "address": "Madhapur Hitech Rd, Hyderabad",
                    "lat": 17.4483,
                    "lng": 78.3915,
                    "hours": "06:00 - 22:00",
                },
                {
                    "key": "paws_petcare",
                    "owner": "owner2@nexq.app",
                    "name": "HappyPaws Vet & Vaccination Clinic",
                    "category": "PET_CARE",
                    "address": "Mehdipatnam Ring Rd, Hyderabad",
                    "lat": 17.3945,
                    "lng": 78.4400,
                    "hours": "09:00 - 20:00",
                },
                {
                    "key": "wehub_coworking",
                    "owner": "owner2@nexq.app",
                    "name": "T-Works Coworking Visitor Desk",
                    "category": "COWORKING",
                    "address": "Raidurg Knowledge City, Hyderabad",
                    "lat": 17.4345,
                    "lng": 78.3820,
                    "hours": "08:00 - 21:00",
                },
                # Distant venue (~24 km) for 15km vs 30km PostGIS radius check
                {
                    "key": "cvr_campus_tech",
                    "owner": "owner2@nexq.app",
                    "name": "CVR Innovation & Device Helpdesk",
                    "category": "TECH",
                    "address": "Vastunagar, Mangalpalli, Ibrahimpatnam",
                    "lat": 17.1965,
                    "lng": 78.5975,
                    "hours": "09:00 - 17:30",
                },
            ]

            business_ids: dict[str, uuid.UUID] = {}
            for b in businesses_spec:
                bid = det_uuid(f"biz:{b['key']}")
                cur.execute(
                    """
                    INSERT INTO businesses
                        (business_id, owner_id, name, category, address, location, is_open, operating_hours)
                    VALUES (
                        %s, %s, %s, %s, %s,
                        ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
                        TRUE, %s
                    )
                    ON CONFLICT (business_id) DO UPDATE SET
                        name = EXCLUDED.name,
                        category = EXCLUDED.category,
                        address = EXCLUDED.address
                    RETURNING business_id;
                    """,
                    (
                        bid,
                        user_ids[b["owner"]],
                        b["name"],
                        b["category"],
                        b["address"],
                        b["lng"],
                        b["lat"],
                        b["hours"],
                    ),
                )
                business_ids[b["key"]] = cur.fetchone()["business_id"]

            # ------------------------------------------------------------------
            # 3. Staff Members
            # ------------------------------------------------------------------
            staff_spec = [
                ("staff@nexq.app", "apollo_care", "Sneha Kapoor", "MANAGER", "+919800000201"),
                ("staff.bank@nexq.app", "state_metro_bank", "Kiran Kumar", "CASHIER", "+919800000202"),
                ("staff.retail@nexq.app", "freshmart_express", "Ananya Das", "CASHIER", "+919800000203"),
                ("staff.tech@nexq.app", "ifix_tech", "Rohan Mehta", "SUPPORT", "+919800000204"),
            ]
            staff_ids: dict[str, uuid.UUID] = {}
            for email, biz_key, name, srole, phone in staff_spec:
                sid = det_uuid(f"staff:{email}")
                cur.execute(
                    """
                    INSERT INTO staff (staff_id, user_id, business_id, name, role, phone)
                    VALUES (%s, %s, %s, %s, %s::staff_role, %s)
                    ON CONFLICT (user_id) DO UPDATE SET
                        business_id = EXCLUDED.business_id,
                        role = EXCLUDED.role
                    RETURNING staff_id;
                    """,
                    (sid, user_ids[email], business_ids[biz_key], name, srole, phone),
                )
                staff_ids[email] = cur.fetchone()["staff_id"]

            # ------------------------------------------------------------------
            # 4. Queues & Counters (31 queues covering all 29 venues)
            # ------------------------------------------------------------------
            queues_spec = [
                {
                    "key": "apollo_opd",
                    "biz": "apollo_care",
                    "qnum": 1,
                    "service_type": "General OPD Consultation",
                    "code": 0,
                    "s_default": 6.0,
                    "counters": [
                        (1, "OPD Desk 1", "ACTIVE", "staff@nexq.app"),
                        (2, "OPD Desk 2", "ACTIVE", None),
                        (3, "OPD Desk 3", "IDLE", None),
                    ],
                },
                {
                    "key": "apollo_lab",
                    "biz": "apollo_care",
                    "qnum": 2,
                    "service_type": "Pathology Lab Sample",
                    "code": 2,
                    "s_default": 5.0,
                    "counters": [
                        (4, "Lab Bay 1", "ACTIVE", None),
                        (5, "Lab Bay 2", "ACTIVE", None),
                    ],
                },
                {
                    "key": "bank_teller",
                    "biz": "state_metro_bank",
                    "qnum": 3,
                    "service_type": "Cash Deposit & Teller",
                    "code": 0,
                    "s_default": 5.5,
                    "counters": [
                        (1, "Teller Counter 1", "ACTIVE", "staff.bank@nexq.app"),
                        (2, "Teller Counter 2", "ACTIVE", None),
                    ],
                },
                {
                    "key": "bank_kyc",
                    "biz": "state_metro_bank",
                    "qnum": 4,
                    "service_type": "Loan & KYC Verification",
                    "code": 1,
                    "s_default": 11.0,
                    "counters": [(3, "KYC Desk 3", "ACTIVE", None)],
                },
                {
                    "key": "freshmart_billing",
                    "biz": "freshmart_express",
                    "qnum": 5,
                    "service_type": "Express Billing",
                    "code": 0,
                    "s_default": 4.0,
                    "counters": [
                        (1, "Express Till 1", "ACTIVE", "staff.retail@nexq.app"),
                        (2, "Express Till 2", "ACTIVE", None),
                    ],
                },
                {
                    "key": "ifix_repair",
                    "biz": "ifix_tech",
                    "qnum": 6,
                    "service_type": "Device Diagnostics & Repair",
                    "code": 1,
                    "s_default": 10.0,
                    "counters": [(1, "Genius Bench 1", "ACTIVE", "staff.tech@nexq.app")],
                },
                {
                    "key": "carewell_cardio",
                    "biz": "carewell_hospital",
                    "qnum": 7,
                    "service_type": "Cardiology Specialist",
                    "code": 1,
                    "s_default": 12.0,
                    "counters": [(1, "Suite 1", "ACTIVE", None), (2, "Suite 2", "ACTIVE", None)],
                },
                {
                    "key": "deccan_accounts",
                    "biz": "deccan_bank",
                    "qnum": 8,
                    "service_type": "Account Opening & Passbook",
                    "code": 2,
                    "s_default": 7.5,
                    "counters": [(1, "Desk 1", "ACTIVE", None), (2, "Desk 2", "IDLE", None)],
                },
                {
                    "key": "megamart_returns",
                    "biz": "megamart_retail",
                    "qnum": 9,
                    "service_type": "Returns & Exchange Desk",
                    "code": 1,
                    "s_default": 8.0,
                    "counters": [(1, "Returns Counter 1", "ACTIVE", None)],
                },
                {
                    "key": "cvr_helpdesk",
                    "biz": "cvr_campus_tech",
                    "qnum": 10,
                    "service_type": "Hardware & Lab Support",
                    "code": 0,
                    "s_default": 6.5,
                    "counters": [(1, "Helpdesk 1", "ACTIVE", None)],
                },
            ]

            extra_queues = [
                ("vijaya_diagnostics", "Fast-Track Blood & ECG Panel", 2, 5.0),
                ("medplus_pharmacy", "Prescription Pickup Counter", 2, 3.5),
                ("clove_dental", "Dental Checkup & Scaling", 1, 12.0),
                ("lenskart_optical", "Eye Refraction & Frame Fitting", 0, 7.0),
                ("lakme_salon", "Haircut & Styling Chair", 1, 15.0),
                ("meeseva_gov", "Certificate & Aadhaar Verification", 0, 8.0),
                ("passport_seva", "Biometric & Document Verification", 1, 9.0),
                ("osmania_univ", "Transcript & Bonafide Counter", 0, 6.0),
                ("airtel_telecom", "eSIM Activation & Porting", 0, 5.0),
                ("hdfc_insurance", "Motor & Health Claim Desk", 1, 10.0),
                ("hyundai_auto", "Periodic Service Drop-Off", 1, 14.0),
                ("india_post", "Registered Post & Parcel Dispatch", 0, 4.0),
                ("tsspdcl_utilities", "New Meter & Bill Correction", 0, 5.5),
                ("gst_tax_office", "ITR & GST Compliance Desk", 1, 11.0),
                ("nampally_legal", "Affidavit & Stamp Attestation", 1, 12.0),
                ("subregistrar_realestate", "Sale Deed & EC Token", 1, 15.0),
                ("tsrtc_travel", "Express Ticket & Pass Counter", 0, 6.0),
                ("paradise_restaurant", "Dine-In Table & Takeaway Queue", 0, 8.0),
                ("cultfit_fitness", "Body Scan & Trainer Onboarding", 0, 7.0),
                ("paws_petcare", "Pet Checkup & Vaccination", 1, 10.0),
                ("wehub_coworking", "Visitor Badge & Day Pass Desk", 2, 3.0),
            ]
            for idx, (biz_key, svc_name, code, s_def) in enumerate(extra_queues, start=11):
                queues_spec.append(
                    {
                        "key": f"q_{biz_key}",
                        "biz": biz_key,
                        "qnum": idx,
                        "service_type": svc_name,
                        "code": code,
                        "s_default": s_def,
                        "counters": [
                            (1, "Counter 1", "ACTIVE", None),
                            (2, "Counter 2", "ACTIVE", None),
                        ],
                    }
                )

            queue_meta: dict[str, dict] = {}
            for q in queues_spec:
                qid = det_uuid(f"queue:{q['key']}")
                bid = business_ids[q["biz"]]
                cur.execute(
                    """
                    INSERT INTO queues (
                        queue_id, queue_number, business_id, service_type,
                        service_type_code, default_service_mins, rolling_avg_service_mins
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (queue_id) DO UPDATE SET
                        service_type = EXCLUDED.service_type,
                        default_service_mins = EXCLUDED.default_service_mins
                    RETURNING queue_id, queue_number;
                    """,
                    (
                        qid,
                        q["qnum"],
                        bid,
                        q["service_type"],
                        q["code"],
                        q["s_default"],
                        q["s_default"],
                    ),
                )
                row = cur.fetchone()
                active_cnt = sum(1 for c in q["counters"] if c[2] == "ACTIVE")
                queue_meta[q["key"]] = {
                    "queue_id": row["queue_id"],
                    "queue_number": row["queue_number"],
                    "business_id": bid,
                    "service_type": q["service_type"],
                    "code": q["code"],
                    "s_default": q["s_default"],
                    "active_counters": max(active_cnt, 1),
                }

                for cnum, label, cstatus, staff_email in q["counters"]:
                    sid = staff_ids[staff_email] if staff_email else None
                    cur.execute(
                        """
                        INSERT INTO counters (business_id, queue_id, counter_number, label, staff_id, status)
                        VALUES (%s, %s, %s, %s, %s, %s::counter_status)
                        ON CONFLICT (business_id, counter_number) DO UPDATE SET
                            label = EXCLUDED.label,
                            status = EXCLUDED.status,
                            staff_id = EXCLUDED.staff_id;
                        """,
                        (bid, row["queue_id"], cnum, label, sid, cstatus),
                    )

                cur.execute(
                    """
                    INSERT INTO per_queue_regression_models (queue_id, model_file, algorithm, sample_count)
                    VALUES (%s, %s, 'ColdStart', 50)
                    ON CONFLICT (queue_id) DO NOTHING;
                    """,
                    (row["queue_id"], f"models/model_{row['queue_id']}.joblib"),
                )

            cur.execute(
                "SELECT setval(pg_get_serial_sequence('queues', 'queue_number'), GREATEST((SELECT MAX(queue_number) FROM queues), 1));"
            )

            # ------------------------------------------------------------------
            # 5. Live Seeded Queue Tickets (GREEN / AMBER / RED pins)
            # ------------------------------------------------------------------
            live_tickets_spec = [
                ("apollo_opd", ["priya@nexq.app", "cust01@nexq.app"]),
                ("bank_teller", [f"cust{i:02d}@nexq.app" for i in range(2, 9)]),
                (
                    "ifix_repair",
                    ["rahul@nexq.app"] + [f"cust{i:02d}@nexq.app" for i in range(1, 16)],
                ),
            ]

            for qkey, cust_emails in live_tickets_spec:
                qm = queue_meta[qkey]
                qid = qm["queue_id"]
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM queue_tickets WHERE queue_id = %s AND status = 'WAITING'",
                    (qid,),
                )
                if cur.fetchone()["cnt"] == 0:
                    for pos, c_email in enumerate(cust_emails, start=1):
                        seq = 100 + pos
                        ticket_id = f"NQ-{qm['queue_number']}-{seq}"
                        people_ahead = pos - 1
                        est_wait = round(
                            (people_ahead / max(qm["active_counters"], 1)) * qm["s_default"],
                            2,
                        )
                        joined_at = now - timedelta(minutes=max(1, (len(cust_emails) - pos + 1) * 2))
                        cur.execute(
                            """
                            INSERT INTO queue_tickets (
                                ticket_id, queue_id, customer_id, seq_number,
                                is_priority_pass, position_in_line, est_wait_mins,
                                status, people_ahead_at_join, active_counters_at_join,
                                rolling_avg_at_join, joined_at
                            )
                            VALUES (%s, %s, %s, %s, FALSE, %s, %s, 'WAITING', %s, %s, %s, %s)
                            ON CONFLICT (ticket_id) DO NOTHING;
                            """,
                            (
                                ticket_id,
                                qid,
                                customer_ids[c_email],
                                seq,
                                pos,
                                est_wait,
                                people_ahead,
                                qm["active_counters"],
                                qm["s_default"],
                                joined_at,
                            ),
                        )
                        expires_at = now + timedelta(hours=4)
                        qr_token, nonce = sign_qr_token(ticket_id, qid, expires_at, secret_key)
                        cur.execute(
                            """
                            INSERT INTO qr_checkin_passes (
                                qr_token, ticket_id, queue_id, customer_id, nonce, expires_at, is_used
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, FALSE)
                            ON CONFLICT (qr_token) DO NOTHING;
                            """,
                            (qr_token, ticket_id, qid, customer_ids[c_email], nonce, expires_at),
                        )

                    cur.execute(
                        "UPDATE queues SET waiting_count = %s, ticket_seq = %s WHERE queue_id = %s;",
                        (len(cust_emails), 100 + len(cust_emails), qid),
                    )

            # ------------------------------------------------------------------
            # 6. Rewards Catalog
            # ------------------------------------------------------------------
            rewards_spec = [
                ("rew_priority", None, "Priority Fast-Track Pass", 50, "PERK", "Skip ahead of standard virtual queue tickets on your next urgent visit."),
                ("rew_pharmacy", "apollo_care", "15% Pharmacy Discount", 80, "DISCOUNT", "15% off prescribed medicines at Apollo Care Pharmacy counter."),
                ("rew_bank_dd", "state_metro_bank", "Zero-Fee Demand Draft Voucher", 100, "VOUCHER", "Waives processing fees on one Demand Draft or Banker's Cheque."),
                ("rew_freshmart", "freshmart_express", "Express Checkout ₹100 Off", 70, "VOUCHER", "Redeem ₹100 off on billing above ₹799 at FreshMart Express."),
                ("rew_ifix", "ifix_tech", "Free Screen Guard & Diagnostics", 90, "PERK", "Complimentary tempered glass installation and device health check."),
            ]
            for rkey, biz_key, rname, pts_req, rtype, rdesc in rewards_spec:
                rid = det_uuid(f"reward:{rkey}")
                bid = business_ids[biz_key] if biz_key else None
                cur.execute(
                    """
                    INSERT INTO rewards (reward_id, business_id, name, points_required, type, description, is_active)
                    VALUES (%s, %s, %s, %s, %s::reward_type, %s, TRUE)
                    ON CONFLICT (reward_id) DO UPDATE SET
                        name = EXCLUDED.name,
                        points_required = EXCLUDED.points_required;
                    """,
                    (rid, bid, rname, pts_req, rtype, rdesc),
                )

            # ------------------------------------------------------------------
            # 7. Historical Service Logs & Feedback (50 rows per queue via executemany)
            # ------------------------------------------------------------------
            sample_comments = [
                "Smooth digital check-in, counter called right on estimate.",
                "Minimal lobby crowding thanks to live countdown.",
                "Fast service and courteous counter staff.",
                "Prediction was within 1 minute of my actual wait!",
                "Super convenient QR arrival scan, no paper token needed.",
                "Helpful multi-language interface and clear turn chime.",
            ]
            all_cust_list = list(customer_ids.values())

            for qm in queue_meta.values():
                qid = qm["queue_id"]
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM service_logs_and_feedback WHERE queue_id = %s",
                    (qid,),
                )
                existing_logs = cur.fetchone()["cnt"]
                if existing_logs < 50:
                    to_insert = 50 - existing_logs
                    s_roll = qm["s_default"]
                    batch: list[tuple] = []
                    for _ in range(to_insert):
                        days_ago = rng.uniform(0.2, 24.0)
                        hour = rng.choice([9, 10, 11, 12, 14, 15, 16, 17, 18, 19])
                        created_at = (now - timedelta(days=days_ago)).replace(
                            hour=hour, minute=rng.randint(0, 59), second=0, microsecond=0
                        )
                        dow = created_at.weekday()
                        people_ahead = rng.randint(1, 18)
                        active_counters = rng.randint(1, max(qm["active_counters"], 2))
                        peak_mult = 1.18 if hour in (10, 11, 17, 18) else 0.96
                        actual_service = max(
                            1.5,
                            rng.gauss(qm["s_default"] * peak_mult, max(0.5, qm["s_default"] * 0.12)),
                        )
                        base_wait = (people_ahead / active_counters) * s_roll * peak_mult + qm["code"] * 0.8
                        actual_wait = max(0.5, base_wait + rng.gauss(0.0, 0.9))
                        s_roll = 0.85 * s_roll + 0.15 * actual_service

                        has_rating = rng.random() < 0.65
                        rating = rng.choices([5, 4, 3], weights=[0.6, 0.3, 0.1])[0] if has_rating else None
                        comment = rng.choice(sample_comments) if has_rating else None
                        cust_id = rng.choice(all_cust_list)

                        batch.append(
                            (
                                qid,
                                cust_id,
                                qm["business_id"],
                                round(actual_wait, 2),
                                round(actual_service, 2),
                                people_ahead,
                                active_counters,
                                qm["code"],
                                hour,
                                dow,
                                round(s_roll, 3),
                                rating,
                                comment,
                                created_at,
                            )
                        )

                    cur.executemany(
                        """
                        INSERT INTO service_logs_and_feedback (
                            queue_id, ticket_id, customer_id, business_id,
                            actual_wait_mins, actual_service_mins,
                            people_ahead_at_join, active_counters_at_join,
                            service_type_code, hour_of_day, day_of_week,
                            rolling_avg_service_mins, star_rating, comment, created_at
                        )
                        VALUES (%s, NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                        """,
                        batch,
                    )

                    cur.execute(
                        "UPDATE queues SET rolling_avg_service_mins = %s WHERE queue_id = %s",
                        (round(s_roll, 3), qid),
                    )

            cur.execute(
                """
                UPDATE businesses b
                SET
                    reputation_score = COALESCE(agg.avg_rating, 4.5),
                    total_ratings = COALESCE(agg.cnt, 0)
                FROM (
                    SELECT business_id, ROUND(AVG(star_rating)::numeric, 2) AS avg_rating, COUNT(*) AS cnt
                    FROM service_logs_and_feedback
                    WHERE star_rating IS NOT NULL
                    GROUP BY business_id
                ) agg
                WHERE b.business_id = agg.business_id;
                """
            )

        conn.commit()
    print("NexQ seed completed successfully (25 sectors, 29 venues).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed NexQ PostgreSQL + PostGIS database.")
    parser.add_argument("--reset", action="store_true", help="Truncate all tables before seeding.")
    args = parser.parse_args()
    try:
        seed_database(reset=args.reset)
    except Exception as exc:
        print(f"Seed failed: {exc}", file=sys.stderr)
        sys.exit(1)

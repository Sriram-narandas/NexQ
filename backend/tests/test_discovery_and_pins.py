"""Integration tests for PostGIS ST_DWithin radius discovery, 25+ sectors, dynamic sectors, and crowd pins."""

from __future__ import annotations

import time

import pytest

from app.ml_predictor import classify_crowd_pin
from tests.conftest import login_as


@pytest.mark.parametrize(
    ("people_ahead", "est_wait_mins", "expected"),
    [
        (0, 0.0, "GREEN"),
        (5, 14.9, "GREEN"),
        (5, 15.0, "AMBER"),
        (6, 8.0, "AMBER"),
        (15, 35.0, "AMBER"),
        (16, 5.0, "RED"),
        (2, 35.1, "RED"),
    ],
)
def test_crowd_pin_thresholds(people_ahead: int, est_wait_mins: float, expected: str):
    assert classify_crowd_pin(people_ahead, est_wait_mins) == expected


@pytest.mark.asyncio
async def test_postgis_radius_and_25_sectors_discovery(api_client):
    sectors_res = await api_client.get("/api/v1/sectors")
    assert sectors_res.status_code == 200
    sectors_payload = sectors_res.json()
    assert sectors_payload["count"] == 25

    t0 = time.perf_counter()
    res_15 = await api_client.get("/api/v1/discover?lat=17.3850&lng=78.4867&radius_km=15")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert res_15.status_code == 200
    payload_15 = res_15.json()
    assert payload_15["count"] == 28
    assert elapsed_ms < 500.0

    distances = [b["distance_meters"] for b in payload_15["businesses"]]
    assert distances == sorted(distances)

    pins = {b["name"]: b["crowd_pin"] for b in payload_15["businesses"]}
    assert pins["Apollo Care Clinic & Diagnostics"] == "GREEN"
    assert pins["State Metro Bank — Jubilee Branch"] == "AMBER"
    assert pins["iFix Authorized Tech Care"] == "RED"

    # Radius 30km includes CVR Innovation Helpdesk (~24 km)
    res_30 = await api_client.get("/api/v1/discover?lat=17.3850&lng=78.4867&radius_km=30")
    assert res_30.status_code == 200
    assert res_30.json()["count"] == 29

    # Category filter across multiple sectors
    res_bank = await api_client.get(
        "/api/v1/discover?lat=17.3850&lng=78.4867&radius_km=30&category=BANK"
    )
    assert res_bank.status_code == 200
    bank_items = res_bank.json()["businesses"]
    assert len(bank_items) == 2
    assert all(b["category"] == "BANK" for b in bank_items)

    res_salon = await api_client.get(
        "/api/v1/discover?lat=17.3850&lng=78.4867&radius_km=30&category=SALON"
    )
    assert res_salon.status_code == 200
    assert len(res_salon.json()["businesses"]) == 1


@pytest.mark.asyncio
async def test_dynamic_sector_and_business_creation_from_owner_portal(api_client):
    owner = await login_as(api_client, "owner@nexq.app")
    cust = await login_as(api_client, "customer@nexq.app")

    # Customers cannot create sectors
    r_forbid = await api_client.post(
        "/api/v1/sectors",
        json={"name": "EV Charging Hub", "default_service_mins": 12.0},
        headers=cust["headers"],
    )
    assert r_forbid.status_code == 403

    # Owner creates a dynamic sector
    r_sec = await api_client.post(
        "/api/v1/sectors",
        json={"name": "EV Charging Hub", "default_service_mins": 12.0},
        headers=owner["headers"],
    )
    assert r_sec.status_code == 201, r_sec.text
    assert r_sec.json()["sector"]["sector_code"] == "EV_CHARGING_HUB"
    assert r_sec.json()["sector"]["is_custom"] is True

    # Owner adds a new venue in another brand-new inline custom sector
    r_biz = await api_client.post(
        "/api/v1/owner/businesses",
        json={
            "name": "SolarBike Swap Station",
            "sector_name": "Battery Swap",
            "address": "Madhapur Main Rd, Hyderabad",
            "lat": 17.3900,
            "lng": 78.4800,
            "operating_hours": "06:00 - 23:00",
            "service_type": "Rapid Battery Exchange",
            "default_service_mins": 4.0,
            "num_counters": 2,
        },
        headers=owner["headers"],
    )
    assert r_biz.status_code == 201, r_biz.text
    assert r_biz.json()["sector_code"] == "BATTERY_SWAP"

    # Discover endpoint immediately finds it by the newly created dynamic sector
    disc = await api_client.get(
        "/api/v1/discover?lat=17.3850&lng=78.4867&radius_km=15&category=BATTERY_SWAP"
    )
    assert disc.status_code == 200
    assert disc.json()["count"] == 1
    assert disc.json()["businesses"][0]["name"] == "SolarBike Swap Station"

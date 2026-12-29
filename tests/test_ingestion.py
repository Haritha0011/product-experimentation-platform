import json

import boto3
import numpy as np
import pytest
import sqlglot
from generate_raw import ROOT, assign_variant, simulate
from load_snowflake import COLUMNS, statements
from moto import mock_aws
from upload_to_s3 import sync


@pytest.fixture(scope="module")
def sim():
    cfg = json.loads((ROOT / "config" / "simulation.json").read_text())
    cal = json.loads((ROOT / "config" / "olist_calibration.json").read_text())
    return simulate(cfg, cal, 4000)


def test_assignment_is_stable_and_balanced():
    ids = [f"U{i}" for i in range(20_000)]
    a = assign_variant(ids, "salt")
    assert (a == assign_variant(ids, "salt")).all()
    assert abs(a.mean() - 0.5) < 0.015
    assert abs(np.corrcoef(a, assign_variant(ids, "other"))[0, 1]) < 0.03


def test_simulated_tables_are_consistent(sim):
    tables = sim[0]
    orders, refunds = tables["orders"], tables["refunds"]
    assert orders["order_id"].is_unique
    assert set(orders["user_id"]) <= set(tables["users"]["user_id"])
    joined = refunds.merge(orders, on="order_id")
    assert (joined["refund_ts"] >= joined["order_ts"]).all()
    assert (joined["order_status"] == "completed").all()
    x = tables["experiment_exposures"]
    assert x["exposure_ts"].between("2026-04-06", "2026-05-18").all()
    assert x.groupby("user_id")["variant"].nunique().max() == 1


def test_snowflake_loader_sql_parses_and_covers_every_source():
    assert set(COLUMNS) == {
        "users",
        "orders",
        "refunds",
        "support_tickets",
        "subscription_events",
        "experiment_exposures",
        "events",
        "sessions",
        "user_features",
    }
    for table in COLUMNS:
        for sql in statements(table):
            sqlglot.parse_one(sql, read="snowflake")


@mock_aws
def test_s3_sync_uploads_once(tmp_path, monkeypatch):
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(key, "test")
    monkeypatch.delenv("AWS_CA_BUNDLE", raising=False)
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket="test-landing")
    for d in ("2026-01-05", "2026-01-06"):
        part = tmp_path / "clickstream" / f"dt={d}"
        part.mkdir(parents=True)
        (part / "part-000.parquet").write_bytes(b"x")
    assert sync(tmp_path, "test-landing", "raw", "2026-01-05", client=s3) == 1
    assert sync(tmp_path, "test-landing", "raw", client=s3) == 1
    assert sync(tmp_path, "test-landing", "raw", client=s3) == 0

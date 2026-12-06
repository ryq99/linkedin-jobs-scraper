import store
from schemas import Job


def make_job(job_id="123", ts="2026-07-18-05-00", **kw):
    return Job(
        job_id=job_id,
        job_url=f"https://www.linkedin.com/jobs/view/{job_id}/",
        search_query="data scientist",
        scrape_dt=ts,
        **kw,
    )


def test_upsert_and_seen(tmp_path):
    conn = store.connect(tmp_path / "t.db")
    assert store.seen_ids(conn) == set()
    store.upsert_job(conn, make_job(job_title="DS"))
    assert store.seen_ids(conn) == {"123"}


def test_upsert_conflict_updates_and_counts(tmp_path):
    conn = store.connect(tmp_path / "t.db")
    store.upsert_job(conn, make_job(job_title="old title"))
    store.upsert_job(conn, make_job(job_title="new title", ts="2026-07-19-05-00"))
    row = conn.execute("SELECT job_title, first_seen, last_seen, times_seen FROM jobs").fetchone()
    assert row == ("new title", "2026-07-18-05-00", "2026-07-19-05-00", 2)


def test_touch_last_seen(tmp_path):
    conn = store.connect(tmp_path / "t.db")
    store.upsert_job(conn, make_job())
    store.touch_last_seen(conn, ["123"], "2026-07-20-05-00")
    row = conn.execute("SELECT last_seen, times_seen FROM jobs").fetchone()
    assert row == ("2026-07-20-05-00", 2)


def test_rows_first_seen_filters_by_day(tmp_path):
    conn = store.connect(tmp_path / "t.db")
    store.upsert_job(conn, make_job("a", ts="2026-07-18-05-00"))
    store.upsert_job(conn, make_job("b", ts="2026-07-19-05-00"))
    df = store.rows_first_seen(conn, "2026-07-18")
    assert list(df["job_id"]) == ["a"]


def test_run_log_and_stats(tmp_path):
    conn = store.connect(tmp_path / "t.db")
    run_id = store.record_run(conn, "s", "f", "q", 10, 3, "ok", 2, 1, 0)
    store.record_export(conn, run_id, 7, 2)
    s = store.stats(conn)
    assert s["runs"] == 1
    assert s["last_run"] == ("s", "ok", 10, 3, 2, 7, 2)


def test_connect_adds_yield_columns_to_legacy_runs_table(tmp_path):
    # The production DB predates the yield columns; connect must add them in place.
    import sqlite3
    db = tmp_path / "legacy.db"
    legacy = sqlite3.connect(db)
    legacy.execute("CREATE TABLE runs (run_id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL,"
                   " finished_at TEXT, queries TEXT, jobs_seen INTEGER, jobs_new INTEGER, status TEXT)")
    legacy.execute("INSERT INTO runs (started_at, status) VALUES ('old', 'failed')")
    legacy.commit()
    legacy.close()
    conn = store.connect(db)
    store.connect(db)  # idempotent
    cols = {row[1] for row in conn.execute("PRAGMA table_info(runs)")}
    assert {"details_ok", "details_failed", "details_skipped", "s3_rows", "hf_rows"} <= cols
    assert conn.execute("SELECT details_ok FROM runs WHERE started_at = 'old'").fetchone() == (None,)


def test_full_record_round_trip(tmp_path):
    """Numeric and JSON fields must survive SQLite → DataFrame intact."""
    conn = store.connect(tmp_path / "t.db")
    store.upsert_job(conn, make_job(
        job_title="DS", salary_min=132000.0, salary_max=264000.0,
        applicants_total=194, median_tenure=4.7,
        seniority_dist='{"Senior level": 54}', is_reposted=True,
    ))
    row = store.rows_first_seen(conn, "2026-07-18").iloc[0]
    assert row["salary_min"] == 132000.0
    assert row["applicants_total"] == 194
    assert row["median_tenure"] == 4.7
    assert row["seniority_dist"] == '{"Senior level": 54}'
    assert row["is_reposted"] == 1  # SQLite stores booleans as 0/1


def test_field_completeness(tmp_path):
    conn = store.connect(tmp_path / "t.db")
    store.upsert_job(conn, make_job("a", job_title="DS"))
    store.upsert_job(conn, make_job("b"))
    comp = store.field_completeness(conn, "2026-07-18")
    assert comp["job_id"] == 1.0
    assert comp["job_title"] == 0.5


def test_outbox_dates(tmp_path):
    conn = store.connect(tmp_path / "t.db")
    store.upsert_job(conn, make_job("a", ts="2026-07-18-05-00"))
    store.upsert_job(conn, make_job("b", ts="2026-07-19-05-00"))
    assert store.export_dates(conn) == ["2026-07-18", "2026-07-19"]
    # nothing exported yet -> both need export
    assert store.dates_needing_export(conn, "2026-07-20") == ["2026-07-18", "2026-07-19"]
    store.mark_exported(conn, "2026-07-18", 1)
    assert store.dates_needing_export(conn, "2026-07-20") == ["2026-07-19"]
    # today is always re-included even once recorded (still accumulating)
    store.mark_exported(conn, "2026-07-19", 1)
    assert store.dates_needing_export(conn, "2026-07-19") == ["2026-07-19"]
    assert store.dates_needing_export(conn, "2099-01-01") == []


def test_export_dates_to_s3_writes_and_marks(tmp_path, monkeypatch):
    import export
    conn = store.connect(tmp_path / "t.db")
    store.upsert_job(conn, make_job("a", ts="2026-07-18-05-00"))
    store.upsert_job(conn, make_job("b", ts="2026-07-19-05-00"))
    calls = []
    monkeypatch.setattr(export, "save_results", lambda df, date: calls.append((date, len(df))))
    n = export.export_dates_to_s3(conn, ["2026-07-18", "2026-07-19"])
    assert n == 2
    assert calls == [("2026-07-18", 1), ("2026-07-19", 1)]
    assert store.dates_needing_export(conn, "2099-01-01") == []  # both recorded now

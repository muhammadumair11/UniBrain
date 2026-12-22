"""City uses the Atlas visibility boundary, including for links and tags."""

import json
import sqlite3
from types import SimpleNamespace

from brain.interfaces.dashboard_page import MARKER, render_city
from brain.read.dashboard import atlas


def test_city_projection():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE notes(path,id,title,type,created,updated,
                           frontmatter,status,problem,sensitivity);
        CREATE TABLE links(src,dst,relation,field,line,target,heading,status,seq);
        CREATE TABLE files(path,is_note,sha256);
        INSERT INTO files VALUES ('a',1,'initial'), ('b',1,'hidden');
        CREATE TABLE tags(path,tag);
        INSERT INTO tags VALUES ('a','visible'), ('b','hidden-tag');
        INSERT INTO links(src,dst,status) VALUES
            ('a','b','resolved'), ('b','a','resolved'), ('a','e','resolved'), ('e','a','broken');
    """)
    title = "</script><script>alert(1)</script>"
    for path, sensitivity, fields, error in [
        ("a", "personal", {"due": "2026-02-01", "phone": "hidden-phone"}, None),
        ("b", "private", {}, None),
        ("c", "public", {"use_limits": {"not_for": ["dashboard"]}}, None),
        ("d", "public", {}, "invalid"),
        ("e", "public", {}, None),
    ]:
        db.execute(
            "INSERT INTO notes(path,title,sensitivity,frontmatter,problem) VALUES (?,?,?,?,?)",
            (path, title, sensitivity, json.dumps(fields), error),
        )
    db.commit()
    index = SimpleNamespace(connect=lambda _: db)
    assert "details" not in atlas(index, None)["records"][0]
    page = render_city(index, None)
    from brain.interfaces.dashboard_page import city_snapshot

    version = city_snapshot(index, None)["version"]
    db.execute("UPDATE files SET sha256='private-edit' WHERE path='b'")
    db.commit()
    assert city_snapshot(index, None)["version"] == version
    db.execute("UPDATE files SET sha256='body-edit' WHERE path='a'")
    db.commit()
    assert city_snapshot(index, None)["version"] != version
    db.close()
    assert title not in page and "hidden-phone" not in page and "hidden-tag" not in page
    assert "<script src=" not in page and "data:font/woff2" in page
    data = json.loads(page.split(MARKER.removesuffix("</script>"))[1].split("</script>")[0])
    assert [r["path"] for r in data["records"]] == ["a", "e"]
    assert data["records"][0]["title"] == title
    assert data["records"][0]["details"] == {"due": "2026-02-01"}
    assert [(e["src"], e["dst"]) for e in data["links"]] == [("a", "e")]


def test_city_detects_engine_capture_without_restarting(initialized):
    from support.setup_fixtures import complete, run

    from brain.app.session import Session
    from brain.interfaces.dashboard_server import _view_response

    complete(initialized)
    run(initialized, "onboarding_finish")

    def snapshot(version):
        session = Session(initialized, "ai:dashboard")
        with session.indexing():
            status, body, _, _ = _view_response(
                initialized, "/city-data", {"version": [version]}, session
            )
        assert status == 200
        return json.loads(body)

    first = snapshot("")
    assert snapshot(first["version"]) is None
    run(initialized, "capture", records=[{"type": "note", "title": "New neighbourhood"}])
    second = snapshot(first["version"])
    assert len(second["records"]) == len(first["records"]) + 1
    assert any(row["title"] == "New neighbourhood" for row in second["records"])
    assert snapshot(second["version"]) is None

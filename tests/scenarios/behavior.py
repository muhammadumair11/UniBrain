"""End-to-end contract for versioning, consent and cross-client privacy."""

import json

from _callbacks import client
from _onboarded import ROOT, cli

from brain.agency.permissions import digest
from brain.write import queue


def checked(*args):
    result = cli(*args)
    print("CLI", args[0], result["ok"])
    assert result["ok"], result["errors"]
    return result


def consent(result):
    key = result["data"]["proposal_id"]
    proposal = queue.get(ROOT, key)
    assert proposal
    return checked(
        "--session",
        result["data"]["resume_session"],
        "review",
        "confirm",
        key,
        digest(proposal.files),
        "yes",
    )


def versions():
    made = checked(
        "write", json.dumps({"type": "person", "title": "Lee Finch", "relationship": "Tutor"})
    )
    path = ROOT / made["data"]["path"]
    original = path.read_bytes()
    assert b"type_version: 2" in original, original[:160]
    old = original.replace(b"type_version: 2", b"type_version: 1 # retain this")
    path.write_bytes(old)
    assert checked("read", "Lee Finch")["data"]["properties"]["type_version"] == 2
    preview = checked("migrate", "versions", "person")
    assert preview["data"]["paths"] == [made["data"]["path"]]
    request = checked("migrate", "versions", "person", "--propose")
    assert path.read_bytes() == old
    change = consent(request)
    assert path.read_bytes() == old.replace(b"type_version: 1", b"type_version: 2")
    consent(checked("undo", change["change_id"]))
    assert path.read_bytes() == old
    edited = checked("append", "Lee Finch", "Notes", "Met at the library")
    if edited["data"]["proposal_id"]:
        consent(edited)
    assert b"type_version: 2 # retain this" in path.read_bytes()
    assert b"Met at the library" in path.read_bytes()
    print("PASS migration, exact undo, upgrade during edit")


def boundaries():
    invoke = client(ROOT)

    def call(tool, **args):
        data = invoke(tool, **args)
        print("MCP", tool, data["ok"])
        assert data["ok"], data["errors"]
        return data

    call("session_start")
    read = call("read", ref="Quiet record", depth="full")
    search = call("find", query="riverglass")
    assert read["data"]["withheld"] and not read["data"]["text"]
    assert "riverglass" not in json.dumps(read).lower()
    assert "Quiet record" not in json.dumps(search)
    assert "Lee Finch" in json.dumps(call("find", query="Finch"))
    seat = ROOT / "01 Me/Values/Honesty.md"
    before = seat.read_bytes()
    request = call("update_field", ref="Honesty", name="statement", value="Changed by inference")
    assert request["data"]["proposal_id"] and seat.read_bytes() == before
    end = invoke("session_end")
    # The fixture deliberately has no Git repository.
    assert end["ok"] or [e["code"] for e in end["errors"]] == ["no-repository"]
    assert seat.read_bytes() == before
    print("PASS shared recall, confidential search, owner values protected")


versions()
checked(
    "write",
    json.dumps(
        {
            "type": "note",
            "title": "Quiet record",
            "sensitivity": "confidential",
            "statement": "riverglass",
        }
    ),
)
boundaries()

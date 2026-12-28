from pathlib import Path
import datetime
import hashlib
import json
import pytest
from gltest.direct import VMContext, deploy_contract

ROOT = Path(__file__).resolve().parents[1]
M, P, X = ["0x" + ch * 40 for ch in "123"]
BASE = 1798500000
MH = hashlib.sha256((ROOT / "examples" / "mandate.txt").read_bytes()).hexdigest()
PH = hashlib.sha256((ROOT / "examples" / "proposal.txt").read_bytes()).hexdigest()
RULES = json.dumps((ROOT / "examples" / "mandate.txt").read_text().splitlines()[1:])
ITEMS = json.dumps((ROOT / "examples" / "proposal.txt").read_text().splitlines()[1:])
OK_ROWS = [["compliant", 0], ["compliant", 1], ["compliant", 2]]
INC_ROWS = [["compliant", 0], ["inconclusive", -1], ["compliant", 2]]
BREACH_ROWS = [["compliant", 0], ["breach", 1], ["compliant", 2]]


def digest(v):
    return hashlib.sha256(
        json.dumps(v, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def sender(vm, address):
    from genlayer import Address
    vm.sender = Address(address)


def warp(vm, offset):
    import genlayer as gl
    value = datetime.datetime.fromtimestamp(
        BASE + offset, datetime.timezone.utc
    ).isoformat()
    vm.warp(value)
    gl.message.datetime = value


@pytest.fixture
def env():
    vm = VMContext()
    with vm.activate():
        c = deploy_contract(ROOT / "contracts" / "portfolio_mandate_receipt.py", vm)
        sender(vm, M)
        warp(vm, 0)
        mid = c.create_mandate("core-eth-mandate", "-", P, RULES)
        assert mid == c.current(M, "core-eth-mandate")
        assert mid == digest(["mandate.v1", json.loads(c.mandate(mid))])
        sender(vm, P)
        yield vm, c, mid


def submit(env, rows=OK_ROWS, nonce="run-001", snap=PH, items=ITEMS):
    vm, c, mid = env
    vm.clear_mocks()
    vm.mock_llm("PORTFOLIO_MANDATE_V1", json.dumps(json.dumps({"rows": rows})))
    pid = c.submit_proposal(mid, snap, items, nonce)
    assert pid == digest(["proposal.v1", mid, P, nonce])
    return pid


def test_happy_path_and_events(env):
    vm, c, mid = env
    pid = submit(env)
    audit = json.loads(c.audit(pid))
    assert audit["verdict"] == "compliant"
    assert vm.run_validator()
    assert audit["comparison"]["input"] == digest(audit["bundle"])
    assert not c.usable(pid)

    rec_hash = c.finalize_receipt(pid, PH)
    assert rec_hash == digest(json.loads(c.receipt(pid)))
    assert c.usable(pid)

    with pytest.raises(Exception):
        c.finalize_receipt(pid, PH)

    evs = json.loads(c.events(0))
    assert evs[0] == ["mandate_created", mid, BASE]
    assert evs[1] == ["proposal_audited", pid, BASE]
    assert evs[2] == ["receipt_finalized", pid, BASE]
    assert json.loads(c.events(3)) == []


@pytest.mark.parametrize(
    "field,value",
    [
        ("input", "0" * 64),
        ("reason", "other"),
        ("rows", [["compliant", 1], ["compliant", 0], ["compliant", 2]]),
        ("rows", [["breach", 0], ["compliant", 1], ["compliant", 2]]),
        ("verdict", "breach"),
        ("extra", True),
    ],
)
def test_validator_rejects_tampered_comparison(env, field, value):
    vm, c, mid = env
    pid = submit(env)
    comp = json.loads(c.audit(pid))["comparison"]
    comp[field] = value
    assert not vm.run_validator(
        leader_result=json.dumps(comp, sort_keys=True, separators=(",", ":"))
    )


def test_validator_rejects_verdict_row_mismatch(env):
    vm, c, mid = env
    pid = submit(env, rows=BREACH_ROWS)
    comp = json.loads(c.audit(pid))["comparison"]
    assert comp["verdict"] == "breach"
    comp["verdict"] = "compliant"
    assert not vm.run_validator(
        leader_result=json.dumps(comp, sort_keys=True, separators=(",", ":"))
    )


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [["compliant", 0]],
        [["compliant", 0], ["inconclusive", 0], ["compliant", 2]],
        [["compliant", True], ["compliant", 1], ["compliant", 2]],
        [["compliant", -1], ["compliant", 1], ["compliant", 2]],
        [["compliant", 3], ["compliant", 1], ["compliant", 2]],
        [["pass", 0], ["compliant", 1], ["compliant", 2]],
        "invalid",
        None,
    ],
)
def test_malformed_llm_fails_closed_inconclusive(env, rows):
    vm, c, mid = env
    pid = submit(env, rows=rows)
    assert json.loads(c.audit(pid))["verdict"] == "inconclusive"
    with pytest.raises(Exception):
        c.finalize_receipt(pid, PH)


def test_breach_blocks_finalization_and_supplement(env):
    vm, c, mid = env
    pid = submit(env, rows=BREACH_ROWS)
    assert json.loads(c.audit(pid))["verdict"] == "breach"
    with pytest.raises(Exception):
        c.finalize_receipt(pid, PH)
    with pytest.raises(Exception):
        c.supplement_proposal(pid, MH, ITEMS)


def test_inconclusive_supplement_once_then_finalize(env):
    vm, c, mid = env
    pid = submit(env, rows=INC_ROWS)
    assert json.loads(c.audit(pid))["verdict"] == "inconclusive"

    vm.clear_mocks()
    vm.mock_llm("PORTFOLIO_MANDATE_V1", json.dumps(json.dumps({"rows": OK_ROWS})))
    warp(vm, 60)
    new_verdict = c.supplement_proposal(pid, MH, ITEMS)
    assert new_verdict == "compliant"
    assert vm.run_validator()

    # Second supplement is blocked
    with pytest.raises(Exception):
        c.supplement_proposal(pid, PH, ITEMS)

    # Old snapshot rejected; new snapshot succeeds
    with pytest.raises(Exception):
        c.finalize_receipt(pid, PH)
    c.finalize_receipt(pid, MH)
    assert c.usable(pid)


def test_authorization_replay_and_expiry(env):
    vm, c, mid = env
    # Non-proposer cannot submit
    sender(vm, X)
    with pytest.raises(Exception):
        c.submit_proposal(mid, PH, ITEMS, "unauth-001")

    sender(vm, P)
    pid = submit(env, nonce="run-001")
    # Replay same nonce rejected
    with pytest.raises(Exception):
        submit(env, nonce="run-001")

    # Non-party cannot finalize
    sender(vm, X)
    with pytest.raises(Exception):
        c.finalize_receipt(pid, PH)

    # Expired proposal cannot finalize
    sender(vm, M)
    warp(vm, 86400)
    with pytest.raises(Exception):
        c.finalize_receipt(pid, PH)


@pytest.mark.parametrize("retire", ["revoke", "rotate"])
@pytest.mark.parametrize("finalized", [True, False])
def test_mandate_retirement_disables_usability(env, retire, finalized):
    vm, c, mid = env
    pid = submit(env)
    if finalized:
        c.finalize_receipt(pid, PH)
    before = c.receipt(pid)

    sender(vm, M)
    if retire == "revoke":
        c.revoke_mandate(mid)
    else:
        new_mid = c.create_mandate("core-eth-mandate", mid, P, RULES)
        assert new_mid != mid
        assert c.status(new_mid) == "current"

    assert c.status(mid) == ("revoked" if retire == "revoke" else "superseded")
    assert not c.usable(pid)
    assert c.receipt(pid) == before

    sender(vm, P)
    with pytest.raises(Exception):
        c.submit_proposal(mid, PH, ITEMS, "run-002")

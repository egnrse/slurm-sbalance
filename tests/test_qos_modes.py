# test QOS modes
import json,sys,pytest
from sbalance import sbalance

from types import SimpleNamespace


@pytest.fixture(autouse=True)
def common_mocks(monkeypatch):
    monkeypatch.setattr(
        sbalance.subprocess,
        "check_output",
        lambda *args, **kwargs: b"slurm 23.11.0\n",
    )
    monkeypatch.setattr(sbalance, "getpass", SimpleNamespace(getuser=lambda: "alice"))


def test_account_qos_mode(monkeypatch, capsys):
    """
    Account QOS mode:
      - QOS name is an account name.
      - Usage is grouped by Account.
    """

    # fake slurm output
    qos_output = """Name|GrpTRESMins|Flags|Description
project-a|billing=100|NoDecay|Project A allocation
"""
    assoc_output = """Account|User|QOS|defaultqos
project-a|alice|project-a|project-a
"""
    usage_output = """JobID|User|Account|QOS|State|AllocTRES|ElapsedRaw|Partition
100|alice|project-a|project-a|COMPLETED|billing=4,cpu=4|60|compute
101|alice|project-a|project-a|COMPLETED|billing=2,cpu=2|120|compute
101|alice|project-a|project-a|COMPLETED|billing=1,cpu=2|120|compute
"""

    monkeypatch.setattr(
        sbalance.config,
        "load",
        lambda path=None: SimpleNamespace(
            begin_date="2024-01-01",
            qos_assign="Account",
        ),
    )

    def fake_run_cmd(cmd):
        if cmd[0] == "sacctmgr" and "qos" in cmd:
            return qos_output
        if cmd[0] == "sacctmgr" and "assoc" in cmd:
            return assoc_output
        if cmd[0] == "sacct":
            return usage_output
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(sbalance, "run_cmd", fake_run_cmd)
    monkeypatch.setattr(
        sys,
        "argv",
        ["sbalance", "--user", "alice", "--json"],
    )

    assert sbalance.main() == 0

    result = json.loads(capsys.readouterr().out)

    assert len(result) == 1
    assert result[0]["Account"] == "project-a"
    assert result[0]["Allocation(SU)"] == 100
    assert result[0]["Remaining(SU)"] == 90


def test_user_qos_mode(monkeypatch, capsys):
    """
    User QOS mode:
      - QOS name is a user name.
      - Usage is grouped by User rather than Account.
    """

    # fake slurm output
    qos_output = """Name|GrpTRESMins|Flags|Description
alice|billing=100|NoDecay|Alice personal allocation
"""
    assoc_output = """Account|User|QOS|defaultqos
project-a|alice|alice|alice
"""
    usage_output = """JobID|User|Account|QOS|State|AllocTRES|ElapsedRaw|Partition
200|alice|project-a|alice|COMPLETED|billing=3,cpu=3|120|compute
200|alice|project-a|alice|COMPLETED|billing=4,cpu=3|60|compute
"""

    monkeypatch.setattr(
        sbalance.config,
        "load",
        lambda path=None: SimpleNamespace(
            begin_date="2024-01-01",
            qos_assign="User",
        ),
    )

    def fake_run_cmd(cmd):
        if cmd[0] == "sacctmgr" and "qos" in cmd:
            return qos_output
        if cmd[0] == "sacctmgr" and "assoc" in cmd:
            # User mode must restrict the association query to current user.
            assert "Users=alice" in cmd
            return assoc_output
        if cmd[0] == "sacct":
            # User mode must restrict sacct output to current user.
            assert "--user" in cmd
            assert "alice" in cmd
            assert "-q" in cmd
            assert "alice" in cmd
            return usage_output
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(sbalance, "run_cmd", fake_run_cmd)
    monkeypatch.setattr(
        sys,
        "argv",
        ["sbalance", "--json"],
    )

    assert sbalance.main() == 0

    result = json.loads(capsys.readouterr().out)

    assert len(result) == 1
    assert result[0]["User"] == "alice"
    assert result[0]["Allocation(SU)"] == 100
    assert result[0]["Remaining(SU)"] == 90

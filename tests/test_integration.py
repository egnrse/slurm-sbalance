# general tests
import json,sys,pytest
from sbalance import sbalance

from types import SimpleNamespace


# fake slurm output
QOS_OUTPUT = """Name|GrpTRESMins|Flags|Description
project-a|billing=100|NoDecay|Test project
not-billed|billing=999|Decay|Ignored QOS
"""
ASSOC_OUTPUT = """Account|User|QOS|defaultqos
project-a|alice|project-a|project-a
"""
USAGE_OUTPUT = """JobID|User|Account|QOS|State|AllocTRES|ElapsedRaw|Partition
123|alice|project-a|project-a|COMPLETED|billing=2,cpu=2|60|compute
"""


@pytest.fixture(autouse=True)
def mock_slurm(monkeypatch):
    """Replace Slurm commands and configuration with deterministic test data."""

    monkeypatch.setattr(
        sbalance.subprocess,
        "check_output",
        lambda *args, **kwargs: b"slurm 23.11.0\n",
    )

    monkeypatch.setattr(
        sbalance.config,
        "load",
        lambda path=None: SimpleNamespace(
            begin_date="2024-01-01",
            qos_assign="Account",
        ),
    )

    def fake_run_cmd(cmd):
        if cmd[0] == sbalance.SACCTMGR_COMMAND and "qos" in cmd:
            return QOS_OUTPUT

        if cmd[0] == sbalance.SACCTMGR_COMMAND and "assoc" in cmd:
            return ASSOC_OUTPUT

        if cmd[0] == sbalance.SACCT_COMMAND:
            return USAGE_OUTPUT

        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(sbalance, "run_cmd", fake_run_cmd)


def test_json_balance_output(monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        ["sbalance", "--user", "alice", "--start", "2024-01-01", "--json"],
    )

    assert sbalance.main() == 0

    result = json.loads(capsys.readouterr().out)

    assert len(result) == 1
    assert result[0]["Account"] == "project-a"
    assert result[0]["Description"] == "Test project"
    assert result[0]["Allocation(SU)"] == 100
    assert result[0]["Remaining(SU)"] == 98
    assert result[0]["Remaining(%)"] == 98


def test_csv_output_with_ksu_unit(monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sbalance",
            "--user",
            "alice",
            "--start",
            "2024-01-01",
            "--csv",
            "-k",
        ],
    )

    assert sbalance.main() == 0

    output = capsys.readouterr().out.splitlines()

    assert output[0] == (
        "Account,Description,Allocation(kSU),Remaining(kSU),Remaining(%)"
    )
    assert output[1].startswith("project-a,Test project,0.1,0.098,98.0")


def test_table_output_excludes_non_nodecay_qos(monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        ["sbalance", "--user", "alice", "--start", "2024-01-01"],
    )

    assert sbalance.main() == 0

    output = capsys.readouterr().out

    assert "project-a" in output
    assert "Test project" in output
    assert "not-billed" not in output
    assert "Ignored QOS" not in output

import pytest

from catalog_auditor.cli import main


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["crawl", "--max-products", "0"],
        ["audit", "--parse-id", "../escape"],
        ["audit", "--parse-id", "valid", "--max-age-days", "-1"],
        ["persist", "--audit-id", "valid", "--sqlite", "../outside.sqlite3"],
    ],
)
def test_invalid_arguments_exit_two(args):
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2


def test_missing_artifact_operational_failure(tmp_path, capsys):
    assert main(["audit", "--parse-id", "missing", "--data-dir", str(tmp_path)]) == 1
    assert "Operational failure" in capsys.readouterr().err


def test_quality_rejections_are_success(make_parse, capsys):
    data, parsed = make_parse([{"upc_raw": None}])
    assert main(["--data-dir", str(data), "audit", "--parse-id", parsed["parse_id"]]) == 0
    assert '"invalid": 1' in capsys.readouterr().out

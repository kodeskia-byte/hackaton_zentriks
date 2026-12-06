"""Parser de resultados de scripts/verify_all.py (sin levantar servicios)."""

import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("verify_all", Path(__file__).resolve().parents[2] / "scripts" / "verify_all.py")
verify_all = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_all)


def test_summary_exit_codes():
    ok = [verify_all.result("Stress", "a", "PASS"), verify_all.result("Flows", "b", "SKIP")]
    assert verify_all.summarize(ok) == {"counts": {"PASS": 1, "FAIL": 0, "SKIP": 1}, "exit_code": 0, "total": 2}
    bad = ok + [verify_all.result("Gate", "c", "FAIL", "x" * 500)]
    summary = verify_all.summarize(bad)
    assert summary["exit_code"] == 1 and summary["counts"]["FAIL"] == 1
    assert len(bad[-1]["detail"]) == 160


def test_tables_have_one_row_per_result():
    rows = [verify_all.result("Chaos", "http_500", "PASS", "éxito 0.47 | ok", 1234.6)]
    table = verify_all.render_table(rows).splitlines()
    assert table[0].startswith("MÓDULO") and len(table) == 3 and "1235" in table[2]
    markdown = verify_all.render_markdown(rows)
    assert "| Chaos | http_500 | PASS | éxito 0.47 / ok | 1235 |" in markdown

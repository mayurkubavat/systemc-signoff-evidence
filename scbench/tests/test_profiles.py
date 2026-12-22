"""CRAVE and FC4SC profiles: tests are test case names."""
from scbench import tools


def test_guess_and_case_names(tmp_path):
    crave = tmp_path / "crave"
    (crave / "crave" / "metaSMT").mkdir(parents=True)
    (crave / "crave" / "tests" / "core").mkdir(parents=True)
    (crave / "crave" / "tests" / "core" / "t.cpp").write_text(
        "BOOST_AUTO_TEST_CASE(logical_not_t3) {}\nBOOST_FIXTURE_TEST_CASE( spread_t, F ) {}\n")
    ws = tools.Workspace(str(crave))
    assert ws.profile.name == "crave" and ws.profile.kind == "cases"
    assert ws.case_names() == ["logical_not_t3", "spread_t"]
    assert ws.case_regex(["logical_not_t3", "spread_t"]) == "/(logical_not_t3|spread_t)$"
    assert ws.list_tests("spread")["tests"] == ["spread_t"]

    fc = tmp_path / "fc4sc"
    (fc / "includes").mkdir(parents=True)
    (fc / "includes" / "fc4sc.hpp").write_text("")
    (fc / "test" / "fc4sc").mkdir(parents=True)
    (fc / "test" / "fc4sc" / "a.cpp").write_text("TEST(cross_order, declaration_order) {}\n  TEST_F(F, x) {}\n")
    ws = tools.Workspace(str(fc))
    assert ws.profile.name == "fc4sc"
    assert ws.case_names() == ["F.x", "cross_order.declaration_order"]
    assert ws.case_regex(["cross_order.declaration_order"]) == r"^(cross_order\.declaration_order)$"


def test_run_cases_needs_names(tmp_path):
    (tmp_path / "includes").mkdir()
    (tmp_path / "includes" / "fc4sc.hpp").write_text("")
    assert tools.Workspace(str(tmp_path)).run_cases([])["passed"] is False


def test_host_env_drops_the_venv(monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", "/x/.venv")
    monkeypatch.setenv("PATH", "/x/.venv/bin:/usr/bin")
    env = tools.host_env()
    assert env["PATH"] == "/usr/bin" and "VIRTUAL_ENV" not in env

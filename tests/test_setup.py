from types import SimpleNamespace

from crewtop import setup_wizard as sw


def runner(calls, code=0):
    def run(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(returncode=code)
    return run


def test_reports_missing_and_signed_out():
    out = []
    rows = sw.check(which=lambda k: "/bin/claude" if k == "claude" else None, run=runner([], code=1))
    sw.show(rows, out.append)
    text = "\n".join(out)
    assert "giriş yapılmamış" in text and "KURULU DEĞİL" in text and "Manager için" in text


def test_login_runs_the_cli_itself():
    calls, answers = [], iter(["1", "q"])
    sw.main(which=lambda k: f"/bin/{k}", run=runner(calls), ask=lambda _: next(answers), say=lambda _: None)
    assert ["/bin/claude", "auth", "login"] in calls


def test_install_is_not_run_without_yes():
    calls, answers = [], iter(["2", "", "q"])
    sw.main(which=lambda k: None, run=runner(calls), ask=lambda _: next(answers), say=lambda _: None)
    assert calls == []

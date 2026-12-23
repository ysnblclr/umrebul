"""Birleştirme kapısı: yalnızca her şey gerçekten geçtiyse açılmalı. Ayrıca iş akışlarının kapıyla tutarlılığı."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import ironbee_security  # noqa: E402
import merge_gate as g  # noqa: E402

WF = ROOT / ".github" / "workflows"


def conn(*nodes, more=False):
    return {"pageInfo": {"hasNextPage": more}, "nodes": list(nodes)}


def pr(**kw):
    return {"number": 7, "state": "OPEN", "isDraft": False, "isCrossRepository": False, "baseRefName": "main", "defaultBranch": "main",
            "headRefOid": "abc", "mergeable": "MERGEABLE", "authorAssociation": "OWNER", "changedFiles": 1, "reviewDecision": None,
            "labels": conn(), "latestOpinionatedReviews": conn(),
            "reviewThreads": {"pageInfo": {"hasNextPage": False}, "nodes": [{"isResolved": True}]}, **kw}


def checks(**override):
    out = []
    for name, app in g.REQUIRED.items():
        c = {"name": name, "app": app, "status": "completed", "conclusion": "success"}
        c.update(override.get(name.split()[0], {}))
        out.append(c)
    return out


def decide(p=None, c=None, s=(), f=("web/app.js",)):
    return g.decide(p or pr(), checks() if c is None else c, list(s), [{"filename": x} if isinstance(x, str) else x for x in f])


def test_all_green_merges():
    assert decide() == []


@pytest.mark.parametrize("change,word", [
    ({"state": "MERGED"}, "açık değil"), ({"isDraft": True}, "taslak"), ({"baseRefName": "dev"}, "Hedef dal"),
    ({"isCrossRepository": True}, "depo dışından"), ({"authorAssociation": "NONE"}, "depo dışından"),
    ({"authorAssociation": "CONTRIBUTOR"}, "depo dışından"),
    ({"labels": conn({"name": g.MANUAL_LABEL})}, "etiketi"), ({"mergeable": "CONFLICTING"}, "çakışma"),
    ({"mergeable": "UNKNOWN"}, "hesaplamadı"), ({"changedFiles": 2}, "okunamadı"), ({"reviewDecision": "CHANGES_REQUESTED"}, "Değişiklik istendi"),
    ({"latestOpinionatedReviews": conn({"state": "CHANGES_REQUESTED", "author": {"login": "coderabbitai"}})}, "coderabbitai"),
    ({"latestOpinionatedReviews": conn({"state": "CHANGES_REQUESTED", "author": None})}, "Değişiklik istendi"),
    ({"reviewThreads": {"pageInfo": {"hasNextPage": False}, "nodes": [{"isResolved": False}]}}, "Çözülmemiş 1"),
    ({"reviewThreads": {"pageInfo": {"hasNextPage": True}, "nodes": []}}, "yorumlarının tamamı okunamadı"),
    ({"labels": conn(more=True)}, "Etiketlerin tamamı"), ({"latestOpinionatedReviews": conn(more=True)}, "İncelemelerin tamamı"),
])
def test_pr_state_blocks(change, word):
    why = decide(pr(**change))
    assert len(why) == 1 and word in why[0]


@pytest.mark.parametrize("name", list(g.REQUIRED))
def test_every_required_check_is_needed(name):
    assert decide(c=[c for c in checks() if c["name"] != name]) == [f"{name}: henüz sonuç yok"]


@pytest.mark.parametrize("name", [n.split()[0] for n in g.REQUIRED])
@pytest.mark.parametrize("result", ["failure", "skipped", "neutral", "cancelled", "timed_out", "action_required"])
def test_required_check_must_succeed(name, result):
    # CodeRabbit "atlandı" (skipped) ve "kota doldu" (neutral) sonuçları GitHub'da yeşil sayılır, burada sayılmaz
    assert len(decide(c=checks(**{name: {"conclusion": result}}))) == 1


def test_running_check_waits():
    assert decide(c=checks(IronBee={"status": "in_progress", "conclusion": None})) == ["IronBee QA: sürüyor"]


def test_check_from_wrong_app_does_not_count():
    assert "CodeRabbit: henüz sonuç yok" in decide(c=checks(CodeRabbit={"app": "github-actions"}))
    # Zorunlu kontrolle aynı adı taşıyan başka bir uygulamanın hatası da sayılır
    other = {"name": "Testler", "app": "baska", "status": "completed", "conclusion": "failure"}
    assert decide(c=[*checks(), other]) == ["Testler: failure"]


def test_other_failed_checks_and_statuses_block():
    extra = {"name": "IronBee review", "app": "ironbee-ai", "status": "completed", "conclusion": "failure"}
    assert decide(c=[*checks(), extra]) == ["IronBee review: failure"]
    assert decide(c=[*checks(), {**extra, "conclusion": "neutral"}]) == []
    assert decide(s=[{"context": "dis", "state": "error"}]) == ["dis: error"]


@pytest.mark.parametrize("path", [".github/workflows/ci.yml", ".coderabbit.yaml", "tools/merge_gate.py"])
def test_automation_changes_need_a_person(path):
    assert "elle birleştirilmeli" in decide(f=[path])[0]


def test_renaming_a_protected_file_needs_a_person():
    moved = {"filename": "docs/eski.yaml", "previous_filename": ".coderabbit.yaml", "status": "renamed"}
    assert decide(f=[moved]) == ["Otomasyonun kendisi değişiyor, elle birleştirilmeli: .coderabbit.yaml"]
    assert decide(f=[{**moved, "previous_filename": "docs/yeni.md"}]) == []


# ------------------------------------------------------------------ gh çağrılarıyla uçtan uca
class FakeGh:
    def __init__(self, conclusion="success"):
        self.calls, self.conclusion, self.late_statuses, self.later = [], conclusion, [], {}

    def __call__(self, *args):
        self.calls.append(args)
        path = next((a for a in args if a.startswith("repos/")), args[0])
        if path == "graphql":
            seen = sum(c[0] == "graphql" for c in self.calls)
            p = pr(**(self.later if seen > 1 else {}))
            return {"data": {"repository": {"defaultBranchRef": {"name": p.pop("defaultBranch")}, "pullRequest": p}}}
        if "/pulls?state=open" in path:
            return [[{"number": 9}, {"number": 7}]]
        if path.endswith("/pulls"):
            return [{"number": 7, "state": "open", "head": {"sha": "abc"}}, {"number": 3, "state": "closed", "head": {"sha": "abc"}},
                    {"number": 9, "state": "open", "head": {"sha": "baska"}}]
        if "check-runs" in path:
            half = [{**c, "app": {"slug": c["app"]}, "conclusion": self.conclusion} for c in checks()]
            return [{"check_runs": half[:2]}, {"check_runs": half[2:]}]
        if "/status?" in path:
            return [{"statuses": []}, {"statuses": self.late_statuses}]
        if "/files?" in path:
            return [[{"filename": "web/app.js"}]]
        if path.endswith("/merge"):
            return {"sha": "yeni123", "merged": True}
        raise AssertionError(args)


@pytest.fixture
def outputs(tmp_path, monkeypatch):
    for env in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY"):
        monkeypatch.setenv(env, str(tmp_path / env))
    return lambda env: (tmp_path / env).read_text("utf-8") if (tmp_path / env).exists() else ""


def test_main_merges_exact_commit(monkeypatch, outputs):
    fake = FakeGh()
    monkeypatch.setattr(g, "gh", fake)
    assert g.main(["--repo", "a/b", "--pr", "", "--sha", "abc", "--merge"]) == 0
    merge = [c for c in fake.calls if any(str(x).endswith("/merge") for x in c)]
    assert len(merge) == 1 and "sha=abc" in merge[0] and "merge_method=squash" in merge[0]
    assert outputs("GITHUB_OUTPUT") == "merge_sha=yeni123\n"


@pytest.mark.parametrize("args,conclusion", [(["--merge"], "failure"), ([], "success")])
def test_main_does_not_merge(monkeypatch, outputs, args, conclusion):
    fake = FakeGh(conclusion)
    monkeypatch.setattr(g, "gh", fake)
    assert g.main(["--repo", "a/b", "--pr", "7", *args]) == 0
    assert not [c for c in fake.calls if "PUT" in c]
    assert outputs("GITHUB_OUTPUT") == "" and "PR 7" in outputs("GITHUB_STEP_SUMMARY")


def test_failed_status_on_a_later_page_blocks(monkeypatch, outputs):
    fake = FakeGh()
    fake.late_statuses = [{"context": "dis", "state": "failure"}]
    monkeypatch.setattr(g, "gh", fake)
    assert g.main(["--repo", "a/b", "--pr", "7", "--merge"]) == 0
    assert not [c for c in fake.calls if "PUT" in c] and "dis: failure" in outputs("GITHUB_STEP_SUMMARY")


@pytest.mark.parametrize("later,why", [
    ({"labels": conn({"name": g.MANUAL_LABEL})}, "etiketi var"), ({"headRefOid": "yeni"}, "yeni commit"), ({"isDraft": True}, "taslak"),
])
def test_block_added_while_reading_stops_the_merge(monkeypatch, outputs, later, why):
    fake = FakeGh()
    fake.later = later
    monkeypatch.setattr(g, "gh", fake)
    assert g.main(["--repo", "a/b", "--pr", "7", "--merge"]) == 0
    assert not [c for c in fake.calls if "PUT" in c] and why in outputs("GITHUB_STEP_SUMMARY")


def test_stale_commit_is_ignored(monkeypatch, outputs):
    monkeypatch.setattr(g, "gh", FakeGh())
    assert g.main(["--repo", "a/b", "--sha", "eski", "--merge"]) == 0
    assert outputs("GITHUB_STEP_SUMMARY") == ""


def test_sweep_merges_first_ready_pr_only(monkeypatch, outputs):
    fake = FakeGh()
    monkeypatch.setattr(g, "gh", fake)
    assert g.main(["--repo", "a/b", "--pr", "", "--sha", "", "--merge"]) == 0
    assert [c[2] for c in fake.calls if "PUT" in c] == ["repos/a/b/pulls/7/merge"]
    monkeypatch.setattr(g, "gh", FakeGh("failure"))
    assert g.main(["--repo", "a/b", "--merge"]) == 0
    assert "PR 9 birleştirilmedi" in outputs("GITHUB_STEP_SUMMARY")


# ------------------------------------------------------------------ iş akışları
def test_every_deploy_path_tests_first_and_skips_old_versions():
    text = (WF / "yayinla.yml").read_text("utf-8")
    jobs = dict(re.findall(r"^  (\w+):\n((?:    .*\n|\n)+)", text.split("\njobs:\n")[1], re.M))
    assert "ci.yml" in jobs["test"] and "needs: test" in jobs["kontrol"] and "commits/HEAD" in jobs["kontrol"]
    assert "needs: kontrol" in jobs["yayinla"] and "needs.kontrol.outputs.yayinla == 'true'" in jobs["yayinla"]
    assert [n for n, body in jobs.items() if "spacefast@" in body] == ["yayinla"]
    for name, body in jobs.items():
        assert ("secrets.SPACEFAST_TOKEN" in body) == bool(re.search(r"environment:(?: |\n +name: )yayin\b", body, re.M)), f"{name}: yayın anahtarı yalnızca main'e açık ortamdan gelmeli"
    send = jobs["yayinla"].split("- name: Spacefast'e gönder")[1]
    assert send.index("commits/HEAD") < send.index("spacefast@"), "gönderimden hemen önce sürüm yeniden denetlenmeli"
    assert "docker/seed/umrebul.sqlite3" in jobs["yayinla"], "önbellek yoksa başlangıç verisiyle başlanmalı"
    assert not [p.name for p in WF.glob("*.yml") if p.name != "yayinla.yml" and "spacefast@" in p.read_text("utf-8")]


def test_qa_runs_pr_code_away_from_the_account_key():
    text = (WF / "ironbee-qa.yml").read_text("utf-8")
    start = re.search(r"app_start_command: (.+)", text).group(1)
    assert start == "docker start -a umrebul-qa"  # eylem bu komutu tırnak içine yapıştırıyor; tırnak ya da $ komutu bozar
    assert "app_install_command" not in text and "app_build_command" not in text
    create = text[text.index("docker create"):text.index("- uses: ironbee-ai/")]
    assert "secrets." not in create and ":/app:ro" in create and "docker.sock" not in create


def test_required_names_exist_in_workflows():
    text = "\n".join(p.read_text("utf-8") for p in WF.glob("*.yml"))
    for name, app in g.REQUIRED.items():
        if app == "github-actions":
            assert re.search(rf"^    name: {re.escape(name)}$", text, re.M), name
    listened = re.search(r"workflows: \[(.+)\]", (WF / "birlestir.yml").read_text("utf-8")).group(1).split(", ")
    names = {re.search(r"^name: (.+)$", (WF / f).read_text("utf-8"), re.M).group(1) for f in ("ci.yml", "ironbee-qa.yml")}
    assert set(listened) == names


@pytest.mark.parametrize("wf", sorted(WF.glob("*.yml")), ids=lambda p: p.name)
def test_workflow_hygiene(wf):
    text = wf.read_text("utf-8")
    for ref in re.findall(r"^\s+(?:- )?uses: (\S+)", text, re.M):
        assert ref.startswith("./") or re.search(r"@[0-9a-f]{40}$", ref), f"commit özetiyle sabitlenmeli: {ref}"
    assert re.search(r"^permissions:$", text, re.M), "varsayılan izinler açıkça kısıtlanmalı"
    assert "pull_request_target" not in text
    for block in re.findall(r"run: \|\n((?: {10,}.*\n|\n)+)", text) + re.findall(r"run: ([^|\n].*)", text):
        assert "${{" not in block, "ifadeler run: içine değil env: içine yazılmalı"


# ------------------------------------------------------------------ IronBee güvenlik özeti
@pytest.mark.parametrize("data,code,word", [
    ({"status": "ready", "counts": {"confirmed": {"critical": 0, "high": 0}, "needsValidation": 2}}, 0, "bulgu yok"),
    ({"status": "ready", "counts": {"confirmed": {"high": 1}, "sourceConfirmed": {"critical": 2}}}, 1, "2 kritik, 1 yüksek"),
    ({"status": "off", "counts": {}}, 0, "kapalı"), ({"status": "running", "counts": {}}, 0, "::warning"),
    ({"status": "execution_checkout_too_large", "counts": {}}, 0, "::warning"), ({"status": "yeni_durum", "counts": {}}, 0, "yeni_durum"), ({}, 0, "::warning"), ({"status": "failed", "counts": {"confirmed": {"high": 1}}}, 1, "1 yüksek"),
])
def test_ironbee_security_report(data, code, word):
    got, text = ironbee_security.report(json.loads(json.dumps(data)))
    assert got == code and word in text


def test_ironbee_security_not_configured(monkeypatch, capsys):
    monkeypatch.delenv("IRONBEE_API_KEY", raising=False)
    assert ironbee_security.main() == 0
    assert "::warning" in capsys.readouterr().out

"""Birleştirme kapısı: PR'ın son sürümünde her şey geçtiyse birleştirir, geçmediyse nedenini yazar.

    python tools/merge_gate.py --repo sahip/depo --pr 12 [--merge]
    python tools/merge_gate.py --repo sahip/depo --sha COMMIT [--merge]
    python tools/merge_gate.py --repo sahip/depo [--merge]        açık PR'ların hepsine bakar, ilk hazır olanı birleştirir

GitHub'ın kendi "auto-merge" özelliği atlanan CodeRabbit incelemesini geçmiş saydığı için kural burada: emin olunamayan her durumda birleştirilmez. Yalnızca standart kitaplık ve `gh` kullanır.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

# Kontrolün adı ve onu yazması gereken uygulama (aynı adla başka bir uygulama kontrol yazarsa sayılmaz)
REQUIRED = {"Testler": "github-actions", "Docker imajı": "github-actions", "IronBee QA": "github-actions", "CodeRabbit": "coderabbitai"}
# Kapının ya da incelemenin kendisini değiştiren PR'ları insan birleştirir
PROTECTED = (".github/", ".coderabbit.yaml", "tools/merge_gate.py")
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
MANUAL_LABEL = "elle-birleştir"
BAD = {"failure", "timed_out", "cancelled", "action_required", "startup_failure", "stale"}

QUERY = """query($owner:String!,$name:String!,$n:Int!){repository(owner:$owner,name:$name){defaultBranchRef{name}
 pullRequest(number:$n){number state isDraft isCrossRepository baseRefName headRefOid mergeable authorAssociation changedFiles
  reviewDecision labels(first:100){pageInfo{hasNextPage} nodes{name}} latestOpinionatedReviews(first:100){pageInfo{hasNextPage} nodes{state author{login}}}
  reviewThreads(first:100){pageInfo{hasNextPage} nodes{isResolved}}}}}"""


def decide(pr: dict, checks: list[dict], statuses: list[dict], files: list[dict]) -> list[str]:
    """Birleştirmeye engel olan nedenler. Boş liste: birleştirilebilir."""
    why = []
    if pr["state"] != "OPEN":
        return ["PR açık değil"]
    if pr["isDraft"]:
        why.append("PR taslak durumda")
    if pr["baseRefName"] != pr["defaultBranch"]:
        why.append(f"Hedef dal {pr['defaultBranch']} değil")
    if pr["isCrossRepository"] or pr["authorAssociation"] not in TRUSTED:
        why.append("PR depo dışından geliyor; elle incelenmeli")
    if MANUAL_LABEL in {n["name"] for n in pr["labels"]["nodes"]}:
        why.append(f"“{MANUAL_LABEL}” etiketi var")
    if pr["mergeable"] != "MERGEABLE":
        why.append("main ile çakışma var" if pr["mergeable"] == "CONFLICTING" else "GitHub birleştirilebilirliği henüz hesaplamadı")

    if len(files) != pr["changedFiles"]:
        why.append("Değişen dosyaların tamamı okunamadı")
    # Yeniden adlandırmada eski yol da sayılır: korunan dosya başka ada taşınarak devre dışı bırakılamasın
    names = {n for f in files for n in (f["filename"], f.get("previous_filename")) if n}
    guarded = sorted(n for n in names if n.startswith(PROTECTED))
    if guarded:
        why.append("Otomasyonun kendisi değişiyor, elle birleştirilmeli: " + ", ".join(guarded))

    for name, app in REQUIRED.items():
        runs = [c for c in checks if c["name"] == name and c["app"] == app]
        if not runs:
            why.append(f"{name}: henüz sonuç yok")
        for c in runs:
            if c["status"] != "completed":
                why.append(f"{name}: sürüyor")
            elif c["conclusion"] != "success":
                # CodeRabbit atladığı ya da kotaya takıldığı incelemeyi skipped / neutral bildirir: incelenmiş sayılmaz
                why.append(f"{name}: {c['conclusion']}")
    for c in checks:
        if REQUIRED.get(c["name"]) != c["app"] and c["conclusion"] in BAD:
            why.append(f"{c['name']}: {c['conclusion']}")
    why += [f"{s['context']}: {s['state']}" for s in statuses if s["state"] in ("failure", "error")]

    # "Opinionated": sonradan yazılan düz yorum, önceki "değişiklik istendi" kararını gizlemesin
    blockers = {r["author"]["login"] if r["author"] else "?" for r in pr["latestOpinionatedReviews"]["nodes"] if r["state"] == "CHANGES_REQUESTED"}
    if blockers or pr["reviewDecision"] == "CHANGES_REQUESTED":
        why.append("Değişiklik istendi" + (": " + ", ".join(sorted(blockers)) if blockers else ""))
    threads = pr["reviewThreads"]
    unresolved = sum(not t["isResolved"] for t in threads["nodes"])
    if unresolved:
        why.append(f"Çözülmemiş {unresolved} inceleme yorumu var")
    for name, part in (("İnceleme yorumlarının", threads), ("Etiketlerin", pr["labels"]), ("İncelemelerin", pr["latestOpinionatedReviews"])):
        if part["pageInfo"]["hasNextPage"]:
            why.append(f"{name} tamamı okunamadı")
    return why


def gh(*args: str) -> object:
    p = subprocess.run(["gh", "api", *args], capture_output=True, text=True, encoding="utf-8")
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or p.stdout.strip())
    return json.loads(p.stdout) if p.stdout.strip() else None


def paged(path: str, pick: str) -> list:
    """Tüm sayfalar. `pick`: her sayfadan alınacak liste için jq ifadesi."""
    pages = gh("--paginate", "--slurp", path)
    return [x for page in pages for x in (page if pick == "." else page[pick])]


def pr_for_sha(repo: str, sha: str) -> int | None:
    """Son sürümü tam olarak bu commit olan açık PR (eski commit'in geç biten kontrolü yok sayılır)."""
    prs = [p["number"] for p in gh(f"repos/{repo}/commits/{sha}/pulls") if p["state"] == "open" and p["head"]["sha"] == sha]
    return prs[0] if len(prs) == 1 else None


def read_pr(repo: str, number: int) -> dict:
    owner, name = repo.split("/")
    for _ in range(6):  # GitHub çakışma durumunu ilk soruda hesaplamaya başlar
        r = gh("graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"n={number}")["data"]["repository"]
        pr = {**r["pullRequest"], "defaultBranch": r["defaultBranchRef"]["name"]}
        if pr["mergeable"] != "UNKNOWN":
            break
        time.sleep(4)
    return pr


def load(repo: str, number: int) -> tuple[dict, list, list, list]:
    pr = read_pr(repo, number)
    sha = pr["headRefOid"]
    checks = [{"name": c["name"], "app": c["app"]["slug"], "status": c["status"], "conclusion": c["conclusion"]}
              for c in paged(f"repos/{repo}/commits/{sha}/check-runs?per_page=100", "check_runs")]
    statuses = paged(f"repos/{repo}/commits/{sha}/status?per_page=100", "statuses")
    files = paged(f"repos/{repo}/pulls/{number}/files?per_page=100", ".")
    return pr, checks, statuses, files


def write(env: str, text: str) -> None:
    if os.environ.get(env):
        with open(os.environ[env], "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def review(repo: str, number: int, merge: bool) -> bool:
    """PR'a bakar, sonucu yazar. Birleştirdiyse True."""
    pr, checks, statuses, files = load(repo, number)
    why = decide(pr, checks, statuses, files)
    if merge and not why:
        # Listeler okunurken eklenen etiket ya da inceleme de sayılsın; yeni commit geldiyse okunan sonuçlar onun değil
        latest = read_pr(repo, number)
        same = latest["headRefOid"] == pr["headRefOid"]
        why = decide(latest, checks, statuses, files) if same else ["Karar verilirken yeni commit geldi"]
    merged = None
    if why:
        text = f"### PR {number} birleştirilmedi\n" + "\n".join(f"- {w}" for w in why)
    elif not merge:
        text = f"### PR {number} birleştirilebilir"
    else:
        # sha verildiği için, arada yeni bir commit geldiyse GitHub birleştirmeyi reddeder
        merged = gh("-X", "PUT", f"repos/{repo}/pulls/{number}/merge", "-f", f"sha={pr['headRefOid']}", "-f", "merge_method=squash")
        text = f"### PR {number} birleştirildi\n{merged['sha']}"
        write("GITHUB_OUTPUT", f"merge_sha={merged['sha']}")
    print(text)
    write("GITHUB_STEP_SUMMARY", text)
    return merged is not None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--pr", default="")
    ap.add_argument("--sha", default="")
    ap.add_argument("--merge", action="store_true", help="engel yoksa birleştir")
    a = ap.parse_args(argv)
    if a.pr:
        numbers = [int(a.pr)]
    elif a.sha:
        number = pr_for_sha(a.repo, a.sha)
        numbers = [number] if number else []
    else:
        numbers = sorted(p["number"] for p in paged(f"repos/{a.repo}/pulls?state=open&per_page=100", "."))
    if not numbers:
        print("Bakılacak açık PR yok (ya da bu commit bir PR'ın son sürümü değil).")
    for n in numbers:
        if review(a.repo, n, a.merge):
            break  # main değişti: öbür PR'lar sonraki çalıştırmada yeni main'e göre değerlendirilir
    return 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    raise SystemExit(main())

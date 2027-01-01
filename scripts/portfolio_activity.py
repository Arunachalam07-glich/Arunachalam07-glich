"""Maintain an honest, change-only snapshot of public portfolio repositories.

The daily job records actual repository metadata; it never creates fake commits,
backdates activity, or claims that automation was human-authored.
"""
import json
import os
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

OUTPUT = Path(__file__).resolve().parent / "public_project_activity.json"


def list_repositories(owner, token=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "portfolio-maintenance",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    page = 1
    repos = []
    while True:
        url = (
            f"https://api.github.com/users/{quote(owner, safe='')}/repos"
            f"?type=owner&per_page=100&page={page}"
        )
        try:
            with urlopen(Request(url, headers=headers), timeout=30) as response:
                batch = json.load(response)
        except Exception:
            # No token, header, or API response content in the public log.
            raise RuntimeError("Public repository metadata retrieval failed") from None
        if not isinstance(batch, list):
            raise ValueError("Expected a list of public repositories")
        repos.extend(batch)
        if len(batch) < 100:
            return repos
        page += 1


def snapshot(owner, repos):
    exclusions = {owner.casefold(), "developer-activity"}
    projects = []
    seen = set()
    for repo in repos:
        if repo.get("private") is not False or repo.get("fork") is not False:
            continue
        if repo["owner"]["login"].casefold() != owner.casefold():
            continue
        name = repo["name"]
        if name.casefold() in exclusions:
            continue
        if name.casefold() in seen:
            raise ValueError("Duplicate repository returned by GitHub")
        seen.add(name.casefold())
        projects.append({
            "name": name,
            "last_push_utc": repo["pushed_at"],
            "primary_language": repo["language"],
            "stars": repo["stargazers_count"],
            "forks": repo["forks_count"],
            "archived": repo["archived"],
        })
    projects.sort(key=lambda p: p["name"].casefold())
    return {
        "schema_version": 1,
        "source": "GitHub public repository API",
        "maintained_by": "Automated GitHub Actions portfolio maintenance",
        "note": "Repository metadata; not a log of personal coding activity.",
        "projects": projects,
    }


def update(path, data):
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == payload:
        return False
    temp = path.with_suffix(".tmp")
    temp.write_text(payload, encoding="utf-8")
    temp.replace(path)
    return True


def main():
    owner = os.environ["GITHUB_REPOSITORY_OWNER"]
    # Built-in repo token only. Never use the personal snake token here.
    repos = list_repositories(owner, os.getenv("GH_TOKEN"))
    changed = update(OUTPUT, snapshot(owner, repos))
    print("Portfolio metadata updated." if changed else "No real changes; no update needed.")


if __name__ == "__main__":
    main()

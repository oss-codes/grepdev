#!/usr/bin/env python3
"""
GitHub Candidate Finder
Uses gh CLI + GitHub API to score developer candidates.
pip install requests python-dotenv

Features:
- Configurable spam detection (AI spam, auto PRs, git farming, auto commits)
- Contact info extraction (email, LinkedIn, Twitter, blog, portfolio)
- Multiple export formats (CSV, JSON, custom template)
"""

import subprocess, json, re, sys, csv, os
from datetime import datetime, timezone
from collections import Counter

GH = "gh"  # path to gh CLI binary

# ─── Configurable Spam Filters ─────────────────────────────────────────
DEFAULT_SPAM_FILTERS = {
    "ai_spam": True,          # Copilot/AI-generated commits
    "auto_prs": True,         # Dependabot, Renovate, etc.
    "auto_commits": True,     # GitHub Actions auto-commits
    "git_farming": True,      # Mass trivial commits to own repos
    "burst_uploads": True,    # >20 commits in a single day
    "trivial_prs": True,      # PRs with <5 lines changed
    "hacktoberfest_spam": True,  # Hacktoberfest repo spam
    "follower_farming": True,    # Following bot / social manipulation
    "repo_farming": True,        # Mass repo creation for stats
    "fork_farming": True,        # Forking popular repos without contribution
    "template_spam": True,       # Template-generated READMEs and projects
}

def gh_api(path, jq=None):
    cmd = [GH, "api", path]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return None
    data = json.loads(result.stdout)
    return data

def gh_search(subcmd, query, flags=(), limit=30):
    cmd = [GH, "search", subcmd, query, "--limit", str(limit),
           "--json", get_fields(subcmd)] + list(flags)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return []
    return json.loads(result.stdout)

def get_fields(subcmd):
    fields = {
        "commits": "author,commit,repository",
        "prs": "title,body,additions,deletions,changedFiles,mergedAt,repository,state,author",
        "repos": "fullName,stargazersCount,language,forksCount",
        "code": "path,repository,sha,textMatches,url"
    }
    return fields.get(subcmd, "")

def gh_search_code(query, language=None, owner=None, repo=None, limit=30):
    """Search code on GitHub repositories."""
    flags = []
    if language:
        flags.extend(["--language", language])
    if owner:
        flags.extend(["--owner", owner])
    if repo:
        flags.extend(["--repo", repo])
    
    cmd = [GH, "search", "code", query, "--limit", str(limit),
           "--json", get_fields("code")] + flags
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return []
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return []

def get_readme(login):
    data = gh_api(f"/repos/{login}/{login}/readme")
    if data and "content" in data:
        import base64
        return base64.b64decode(data["content"]).decode("utf-8", errors="ignore")
    return ""

def get_pinned_repos(login):
    """Fetch pinned repos to extract contact info from their READMEs."""
    # GitHub GraphQL query for pinned repositories
    query = f"""
    query {{
      user(login: "{login}") {{
        pinnedItems(first: 6, types: REPOSITORY) {{
          nodes {{
            ... on Repository {{
              name
              owner {{ login }}
            }}
          }}
        }}
      }}
    }}"""
    cmd = [GH, "api", "graphql", "-f", f"query={query}"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return []
    data = json.loads(result.stdout)
    nodes = data.get("data", {}).get("user", {}).get("pinnedItems", {}).get("nodes", [])
    repos = []
    for node in nodes:
        if node and node.get("owner"):
            repos.append(f"{node['owner']['login']}/{node['name']}")
    return repos

def get_repo_readme(owner, repo):
    """Fetch README from a specific repo."""
    data = gh_api(f"/repos/{owner}/{repo}/readme")
    if data and "content" in data:
        import base64
        return base64.b64decode(data["content"]).decode("utf-8", errors="ignore")
    return ""

# ─── Contact Info Extraction ────────────────────────────────────────────

def extract_email(text):
    """Extract email addresses from text."""
    # mailto: links
    mailto = re.findall(r'mailto:([\w.-]+@[\w.-]+\.[a-zA-Z]{2,})', text)
    # Plain emails (avoid false positives)
    plain = re.findall(r'[\w.-]+@[\w.-]+\.[a-zA-Z]{2,}', text)
    all_emails = list(set(mailto + plain))
    # Filter out common false positives
    filtered = [e for e in all_emails if not e.endswith(('.png', '.jpg', '.svg', '.gif'))]
    return filtered[0] if filtered else "NOT FOUND"

def extract_linkedin(text):
    match = re.search(r'linkedin\.com/in/([\w-]+)', text, re.IGNORECASE)
    return f"https://linkedin.com/in/{match.group(1)}" if match else "NOT FOUND"

def extract_twitter(text):
    """Extract Twitter/X handle or URL."""
    # twitter.com/username or x.com/username
    match = re.search(r'(?:twitter\.com|x\.com)/([\w_]+)', text, re.IGNORECASE)
    if match:
        return f"https://twitter.com/{match.group(1)}"
    # @username in text
    match = re.search(r'(?:^|[\s])@([\w_]{3,15})', text)
    if match:
        return f"https://twitter.com/{match.group(1)}"
    return "NOT FOUND"

def extract_urls(text):
    """Extract all URLs from text."""
    urls = re.findall(r'https?://[^\s<>\[\](){}"\']+', text)
    return urls

def extract_portfolio(text, login, blog):
    """Extract portfolio/personal website, excluding known social URLs."""
    urls = extract_urls(text)
    excluded_domains = [
        'linkedin.com', 'twitter.com', 'x.com', 'github.com',
        'youtube.com', 'instagram.com', 'facebook.com',
        'medium.com', 'dev.to', 'hashnode.com'
    ]
    portfolios = []
    for url in urls:
        domain = re.sub(r'^https?://(www\.)?', '', url).split('/')[0].lower()
        if not any(excluded in domain for excluded in excluded_domains):
            portfolios.append(url)
    # Also check blog field
    if blog and blog != "NOT FOUND" and blog not in portfolios:
        portfolios.insert(0, blog)
    return portfolios[0] if portfolios else "NOT FOUND"

def extract_discord(text):
    """Extract Discord username or invite."""
    # Discord username: username#1234 or @username
    match = re.search(r'Discord[:\s]*([\w.]{2,32}#\d{4})', text, re.IGNORECASE)
    if match:
        return match.group(1)
    # Discord invite link
    match = re.search(r'discord\.(?:gg|com)/invite/([\w-]+)', text, re.IGNORECASE)
    if match:
        return f"https://discord.gg/{match.group(1)}"
    return "NOT FOUND"

def extract_contact_info(login, profile, readme, pinned_readmes=""):
    """Extract all contact information from profile and READMEs."""
    combined_text = ""
    
    # Add profile fields
    if profile:
        bio = profile.get("bio") or ""
        blog = profile.get("blog") or ""
        combined_text += bio + " " + blog + " "
    
    # Add README
    combined_text += readme + " "
    combined_text += pinned_readmes
    
    contact = {
        "email": extract_email(combined_text),
        "linkedin": extract_linkedin(combined_text),
        "twitter": extract_twitter(combined_text),
        "blog": blog if profile and profile.get("blog") else "NOT FOUND",
        "portfolio": extract_portfolio(combined_text, login, blog if profile else ""),
        "discord": extract_discord(combined_text),
        "all_urls": extract_urls(combined_text),
        "github_profile": f"https://github.com/{login}",
    }
    
    return contact

# ─── Spam Detection ────────────────────────────────────────────────────

def detect_auto_prs(prs):
    """Detect PRs from auto/bot accounts (Dependabot, Renovate, etc.)."""
    bot_authors = ["dependabot", "renovate", "snyk", "allcontributors", "imgbot", "stale"]
    auto_count = sum(
        1 for pr in prs
        if any(bot in (pr.get("author", {}).get("login") or "").lower() for bot in bot_authors)
    )
    return auto_count

def detect_auto_commits(commits):
    """Detect auto-commits from GitHub Actions, pre-commit hooks, etc."""
    auto_patterns = [
        "github actions",
        "auto-commit",
        "autocommit",
        "pre-commit",
        "husky",
        "lint-staged",
        "update snapshot",
        "update lockfile",
        "bump version",
        "version bump",
        "ci: ",
        "ci(",
    ]
    auto_count = sum(
        1 for c in commits
        if any(pattern in c.get("commit", {}).get("message", "").lower() for pattern in auto_patterns)
    )
    return auto_count

def detect_git_farming(commits, prs, repos=None, login=""):
    """Detect git farming: mass trivial commits to own repos."""
    flags = []
    
    # Build repo star lookup from fetched repos data
    repo_stars = {}
    if repos:
        for r in repos:
            full_name = r.get("full_name", "")
            if full_name:
                repo_stars[full_name.lower()] = r.get("stargazers_count", 0)
    
    # Check for trivial commits (just whitespace or single char changes)
    trivial_msgs = [
        "update readme", "update readme.md",
        "minor fix", "typo", "formatting",
        "wip", "work in progress",
        "test commit", "testing",
    ]
    trivial_count = sum(
        1 for c in commits
        if any(trivial in c.get("commit", {}).get("message", "").lower() for trivial in trivial_msgs)
    )
    if commits and trivial_count / len(commits) > 0.4:
        flags.append("TRIVIAL_COMMITS")
    
    # Check for commits only to own repos (no external contributions)
    # But allow if user has commits to high-impact repos (maintainers commit to their own major projects)
    own_repo_commits = sum(
        1 for c in commits
        if c.get("repository", {}).get("fullName", "").startswith(c.get("author", {}).get("login", "") + "/")
    )
    if commits and own_repo_commits / len(commits) > 0.95:
        # Check if any commits are to repos with >1000 stars (major projects)
        # Use repo_stars lookup since gh search commits doesn't return star counts
        high_impact_commits = 0
        for c in commits:
            repo_name = c.get("repository", {}).get("fullName", "").lower()
            if repo_stars.get(repo_name, 0) > 1000:
                high_impact_commits += 1
        # Also check if user owns/forks any repos with >1000 stars (indicates maintainer status)
        # For forks, check parent repo stars AND if user has commits to the fork
        has_high_impact_repo = False
        for r in (repos or []):
            if r.get("stargazers_count", 0) > 1000:
                has_high_impact_repo = True
                break
            # For forks with 0 stars, check parent repo AND user commits to fork
            if r.get("fork", False) and r.get("stargazers_count", 0) == 0:
                parent_data = gh_api(f"/repos/{r.get('full_name', '')}")
                parent_stars = parent_data.get("parent", {}).get("stargazers_count", 0) if parent_data else 0
                if parent_stars > 1000:
                    # Only count if user has commits to this fork (legitimate work fork)
                    fork_name = r.get("full_name", "").lower()
                    has_commits_to_fork = any(
                        c.get("repository", {}).get("fullName", "").lower() == fork_name
                        for c in commits
                    )
                    # Also check fork's commit history for user's commits
                    if not has_commits_to_fork and login:
                        fork_commits_cmd = [GH, "api", f"/repos/{r.get('full_name', '')}/commits?author={login}", "--jq", "length"]
                        fork_commits_result = subprocess.run(fork_commits_cmd, capture_output=True, text=True)
                        if fork_commits_result.returncode == 0:
                            try:
                                fork_commit_count = int(fork_commits_result.stdout.strip())
                                if fork_commit_count > 0:
                                    has_commits_to_fork = True
                            except ValueError:
                                pass
                    if has_commits_to_fork:
                        has_high_impact_repo = True
                        break
        # If they have high-impact commits or repos, they're likely a maintainer, not a farmer
        if high_impact_commits == 0 and not has_high_impact_repo:
            flags.append("OWN_REPO_ONLY")
    
    # Check for mass single-line PRs (typo fixes across many repos)
    single_line_prs = sum(
        1 for pr in prs
        if pr.get("additions", 0) == 1 and pr.get("deletions", 0) == 1
    )
    if prs and single_line_prs / len(prs) > 0.5:
        flags.append("TYPO_FIX_FARMING")
    
    return flags

def detect_follower_farming(profile):
    """Detect following bot behavior via extreme following/follower ratios."""
    flags = []
    if not profile:
        return flags
    followers = profile.get("followers", 0)
    following = profile.get("following", 0)
    if following <= 0:
        return flags
    ratio = following / max(followers, 1)
    if following > 10000 and ratio > 10:
        flags.append("EXTREME_FOLLOW_BOT")
    elif following > 5000 and ratio > 8:
        flags.append("FOLLOW_BOT")
    elif following > 1000 and ratio > 5:
        flags.append("FOLLOWER_FARMING")
    return flags

def detect_repo_farming(profile, repos, commits):
    """Detect mass repo creation to pad profile stats."""
    flags = []
    if not profile or not repos:
        return flags
    public_repos = profile.get("public_repos", 0)
    created_at = profile.get("created_at", "")
    if not created_at:
        return flags
    try:
        created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        age_months = max(1, (datetime.now(timezone.utc) - created).days / 30)
        age_years = age_months / 12
    except Exception:
        return flags
    repos_per_month = public_repos / age_months
    total_stars = sum(r.get("stargazers_count", 0) for r in repos)
    avg_stars = total_stars / max(1, len(repos))
    own_repos = [r for r in repos if not r.get("fork", False)]
    fork_repos = [r for r in repos if r.get("fork", False)]
    
    # MASS_LOW_QUALITY_REPOS: Only flag young accounts or extreme creation rates
    # Established developers (3+ years) accumulate repos naturally
    if public_repos > 200 and avg_stars < 3:
        if age_years < 3 or repos_per_month > 20:
            flags.append("MASS_LOW_QUALITY_REPOS")
    
    # REPO_FARMING: Very high creation rate on new accounts
    if public_repos > 100 and age_months < 12 and repos_per_month > 15:
        flags.append("REPO_FARMING")
    
    # FORK_COLLECTION: Check if forks are work-related (have commits)
    # Established accounts (5+ years) may have many work forks
    if len(fork_repos) > 50 and len(fork_repos) / max(1, len(repos)) > 0.6:
        if age_years < 5:
            # For younger accounts, check if they have commits to forked repos
            work_forks = _count_work_forks(fork_repos, commits)
            if work_forks / len(fork_repos) < 0.3:
                flags.append("FORK_COLLECTION")
    return flags

def _count_work_forks(fork_repos, commits):
    """Count forks that have commits from the user (legitimate work forks)."""
    if not commits:
        return 0
    fork_names = {r.get("full_name", "").lower() for r in fork_repos}
    work_forks = set()
    for c in commits:
        repo_name = c.get("repository", {}).get("fullName", "").lower()
        if repo_name in fork_names:
            work_forks.add(repo_name)
    return len(work_forks)

def detect_fork_farming(repos, commits, profile=None):
    """Detect forks of popular repos without meaningful contribution."""
    flags = []
    if not repos:
        return flags
    forks = [r for r in repos if r.get("fork", False)]
    if not forks:
        return flags
    
    # Check if forks are work-related (user has commits to them)
    work_forks = _count_work_forks(forks, commits)
    
    # If >50% of forks have commits from user, they're likely work forks
    if work_forks / len(forks) > 0.5:
        return flags
    
    # Get account age for threshold adjustment
    age_years = 0
    if profile and profile.get("created_at"):
        try:
            created = datetime.fromisoformat(profile["created_at"].replace("Z", "+00:00"))
            age_years = (datetime.now(timezone.utc) - created).days / 365
        except Exception:
            pass
    
    total_forks = len(forks)
    zero_star_forks = sum(1 for r in forks if r.get("stargazers_count", 0) == 0)
    no_description = sum(1 for r in forks if not r.get("description"))
    
    # Adjust thresholds based on account age
    # Established developers (5+ years) accumulate forks naturally
    fork_threshold = 20 if age_years < 5 else 100
    zero_star_threshold = 0.8 if age_years < 5 else 0.95
    desc_threshold = 10 if age_years < 5 else 50
    desc_pct_threshold = 0.7 if age_years < 5 else 0.9
    
    # Only flag if user doesn't contribute to their forks
    if total_forks > fork_threshold and zero_star_forks / total_forks > zero_star_threshold:
        flags.append("FORK_FARMING")
    if total_forks > desc_threshold and no_description / total_forks > desc_pct_threshold:
        flags.append("EMPTY_FORKS")
    return flags

def detect_template_spam(repos, readme=""):
    """Detect template-generated READMEs and projects using code search patterns."""
    flags = []
    if not repos:
        return flags
    
    # Common README generator signatures
    readme_generators = [
        "rahuldkjain/github-profile-readme-generator",
        "abhisheknaiidu/awesome-github-profile-readme",
    ]
    
    # Check if README contains generator signatures
    if readme:
        for generator in readme_generators:
            if generator in readme.lower():
                flags.append("README_GENERATOR")
                break
        
        # Check for excessive badge spam (common in generated profiles)
        badge_count = readme.count("img.shields.io")
        if badge_count > 30:
            flags.append("BADGE_SPAM")
    
    # Check repos for template-generated code using gh search code
    # This detects boilerplate/tutorial code copied without modification
    template_patterns = [
        "create-react-app",  # Default CRA output
        "This project was bootstrapped with",
        "npm run build",
    ]
    
    template_matches = 0
    for repo in repos[:10]:  # Check top 10 repos
        repo_name = repo.get("full_name", "")
        if not repo_name:
            continue
        
        for pattern in template_patterns:
            results = gh_search_code(pattern, repo=repo_name, limit=5)
            if results and len(results) > 0:
                template_matches += 1
                break
    
    if repos and template_matches / min(len(repos), 10) > 0.5:
        flags.append("TEMPLATE_PROJECTS")
    
    return flags

def find_candidates_by_code(keyword, language=None, limit=30):
    """Find candidates by searching for specific code patterns."""
    results = gh_search_code(keyword, language=language, limit=limit)

    candidates = {}
    for result in results:
        repo = result.get("repository", {})
        # Parse nameWithOwner (e.g., "owner/repo")
        name_with_owner = repo.get("nameWithOwner", "")
        owner = name_with_owner.split("/")[0] if "/" in name_with_owner else ""
        if owner and owner not in candidates:
            candidates[owner] = {
                "login": owner,
                "repo": name_with_owner,
                "matches": []
            }
        if owner in candidates:
            candidates[owner]["matches"].append({
                "path": result.get("path", ""),
                "url": result.get("url", "")
            })

    return list(candidates.values())

def detect_ai_spam(commits, prs, profile=None, repos=None, readme=None, spam_filters=None):
    if spam_filters is None:
        spam_filters = DEFAULT_SPAM_FILTERS
    
    flags = []
    
    # 1. AI-generated commit style
    if spam_filters.get("ai_spam", True):
        msg_patterns = [
            r'^(feat|fix|chore|docs|refactor|style|test): ',
            r'^(Add|Update|Remove|Fix|Improve) [A-Z]',
        ]
        ai_style = sum(
            1 for c in commits
            if any(re.match(p, c.get("commit", {}).get("message", "")) for p in msg_patterns)
        )
        if commits and ai_style / len(commits) > 0.6:
            flags.append("UNIFORM_AI_COMMIT_STYLE")
        
        # Co-author bot detection
        bot_coauthor = sum(
            1 for c in commits
            if "copilot" in c.get("commit", {}).get("message", "").lower()
            or "co-authored-by: github-actions" in c.get("commit", {}).get("message", "").lower()
        )
        if commits and bot_coauthor / len(commits) > 0.4:
            flags.append("AI_COAUTHOR_HEAVY")
    
    # 2. Burst uploads
    if spam_filters.get("burst_uploads", True):
        dates = [c.get("commit", {}).get("author", {}).get("date", "")[:10] for c in commits]
        daily = Counter(d for d in dates if d)
        if daily and max(daily.values()) > 20:
            flags.append("BURST_UPLOAD")
    
    # 3. Auto PRs
    if spam_filters.get("auto_prs", True):
        auto_pr_count = detect_auto_prs(prs)
        if prs and auto_pr_count / len(prs) > 0.5:
            flags.append("AUTO_PR_BOT")
    
    # 4. Auto commits
    if spam_filters.get("auto_commits", True):
        auto_commit_count = detect_auto_commits(commits)
        if commits and auto_commit_count / len(commits) > 0.4:
            flags.append("AUTO_COMMIT_BOT")
    
    # 5. Git farming
    if spam_filters.get("git_farming", True):
        login = profile.get("login", "") if profile else ""
        farming_flags = detect_git_farming(commits, prs, repos, login)
        flags.extend(farming_flags)
    
    # 6. Trivial PRs
    if spam_filters.get("trivial_prs", True):
        spam_prs = sum(
            1 for pr in prs
            if (pr.get("changedFiles", 0) == 1
                and pr.get("additions", 0) < 5
                and pr.get("state") == "MERGED")
        )
        if prs and spam_prs / len(prs) > 0.5:
            flags.append("TRIVIAL_PRs")
    
    # 7. Hacktoberfest spam
    if spam_filters.get("hacktoberfest_spam", True):
        hacktoberfest_prs = sum(
            1 for pr in prs
            if "hacktoberfest" in (pr.get("repository", {}).get("fullName", "")).lower()
            or "hacktoberfest" in (pr.get("body") or "").lower()
        )
        if prs and hacktoberfest_prs / len(prs) > 0.5:
            flags.append("HACKTOBERFEST_SPAM")
    
    # 8. Follower farming / following bot
    if spam_filters.get("follower_farming", True):
        flags.extend(detect_follower_farming(profile))
    
    # 9. Repo farming
    if spam_filters.get("repo_farming", True):
        flags.extend(detect_repo_farming(profile, repos, commits))
    
    # 10. Fork farming
    if spam_filters.get("fork_farming", True):
        flags.extend(detect_fork_farming(repos, commits, profile))
    
    # 11. Template spam (README generators, boilerplate projects)
    if spam_filters.get("template_spam", True):
        template_flags = detect_template_spam(repos, readme)
        flags.extend(template_flags)
    
    return flags

# ─── Scoring ───────────────────────────────────────────────────────────

def score_candidate(profile, commits, prs, readme, spam_flags):
    score = 0
    
    # Commit history depth
    if profile:
        created = datetime.fromisoformat(profile["created_at"].replace("Z", "+00:00"))
        years = (datetime.now(timezone.utc) - created).days / 365
        score += min(25, int(years * 10))
    
    # Cross-org contributions
    repos = set(c.get("repository", {}).get("fullName", "").split("/")[0] for c in commits)
    login = profile.get("login", "") if profile else ""
    external_orgs = len([r for r in repos if r and r.lower() != login.lower()])
    score += min(20, external_orgs * 4)
    
    # PR quality (has review cycles = commits after PR open)
    quality_prs = sum(1 for pr in prs if pr.get("changedFiles", 0) > 2)
    score += min(20, quality_prs * 2)
    
    # LinkedIn presence
    if readme and extract_linkedin(readme) != "NOT FOUND":
        score += 10
    
    # Community signals (followers as proxy)
    if profile:
        score += min(15, profile.get("followers", 0) // 10)
    
    # Stars on own work
    if profile:
        score += min(10, profile.get("public_repos", 0) // 5)
    
    # Established developer bonus: age + high-impact commits reduce spam penalty severity
    established_bonus = 0
    if profile and years > 5:
        # Check for commits to repos with >1000 stars
        high_impact = sum(1 for c in commits if c.get("repository", {}).get("stargazers_count", 0) > 1000)
        if high_impact > 0:
            established_bonus = min(16, len(spam_flags) * 4)
    
    # Subtract for spam flags, but allow established developer bonus to offset
    score -= max(0, len(spam_flags) * 8 - established_bonus)
    
    return max(0, min(100, score))

def evaluate_candidate(login, spam_filters=None, include_pinned=False):
    print(f"\n🔍 Evaluating @{login}...")
    
    profile = gh_api(f"/users/{login}")
    commits_raw = gh_search("commits", f"author:{login}", limit=50)
    prs_raw = gh_search("prs", f"author:{login} is:merged", limit=30)
    readme = get_readme(login)
    
    # Fetch all repos for farming detection (with pagination support)
    repos_cmd = [GH, "api", f"/users/{login}/repos?per_page=100", "--paginate"]
    repos_result = subprocess.run(repos_cmd, capture_output=True, text=True)
    repos = []
    if repos_result.returncode == 0:
        for line in repos_result.stdout.strip().split("\n"):
            line = line.strip()
            if line:
                try:
                    page = json.loads(line)
                    if isinstance(page, list):
                        repos.extend(page)
                except json.JSONDecodeError:
                    pass
    
    # Fetch pinned repos READMEs for more contact info
    pinned_readmes = ""
    if include_pinned:
        pinned = get_pinned_repos(login)
        for repo in pinned[:3]:
            owner, name = repo.split("/")
            pinned_readmes += get_repo_readme(owner, name) + " "
    
    # Extract all contact info
    contact = extract_contact_info(login, profile, readme, pinned_readmes)
    
    # Detect spam with configurable filters
    spam_flags = detect_ai_spam(commits_raw, prs_raw, profile, repos, readme, spam_filters)
    spam_risk = "LOW" if len(spam_flags) == 0 else "MEDIUM" if len(spam_flags) <= 2 else "HIGH"
    score = score_candidate(profile, commits_raw, prs_raw, readme, spam_flags)
    hire_signal = "YES" if score >= 70 else "MAYBE" if score >= 45 else "NO"
    
    return {
        "login": login,
        "name": profile.get("name", login) if profile else login,
        "score": score,
        "spam_risk": spam_risk,
        "spam_flags": spam_flags,
        "commits_analyzed": len(commits_raw),
        "prs_merged": len(prs_raw),
        "contact": contact,
        "hire_signal": hire_signal,
        "profile_url": f"https://github.com/{login}"
    }

def find_candidates_in_repo(owner_repo):
    """Get top contributors from a specific repo."""
    data = gh_api(f"/repos/{owner_repo}/stats/contributors")
    if not data:
        return []
    contributors = sorted(data, key=lambda x: sum(w["c"] for w in x["weeks"]), reverse=True)
    return [c["author"]["login"] for c in contributors[:15] if c.get("author")]

# ─── Export Formats ────────────────────────────────────────────────────

def print_report(results):
    print("\n" + "="*70)
    print("CANDIDATE FINDER REPORT")
    print("="*70)
    for r in sorted(results, key=lambda x: -x["score"]):
        print(f"\n## {r['name']} (@{r['login']})")
        print(f"   Score:       {r['score']}/100  |  Hire Signal: {r['hire_signal']}")
        print(f"   AI Spam Risk: {r['spam_risk']}")
        print(f"   Commits:     {r['commits_analyzed']} analyzed")
        print(f"   Merged PRs:  {r['prs_merged']}")
        print(f"   Email:       {r['contact']['email']}")
        print(f"   LinkedIn:    {r['contact']['linkedin']}")
        print(f"   Twitter:     {r['contact']['twitter']}")
        print(f"   Blog:        {r['contact']['blog']}")
        print(f"   Portfolio:   {r['contact']['portfolio']}")
        if r['spam_flags']:
            print(f"   🚩 Flags:    {', '.join(r['spam_flags'])}")
        print(f"   GitHub:      {r['profile_url']}")

def export_csv(results, filename="candidates.csv"):
    """Export results to CSV."""
    fieldnames = [
        "name", "login", "score", "hire_signal", "spam_risk",
        "commits_analyzed", "prs_merged", "email", "linkedin",
        "twitter", "blog", "portfolio", "github", "spam_flags"
    ]
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in sorted(results, key=lambda x: -x["score"]):
            writer.writerow({
                "name": r["name"],
                "login": r["login"],
                "score": r["score"],
                "hire_signal": r["hire_signal"],
                "spam_risk": r["spam_risk"],
                "commits_analyzed": r["commits_analyzed"],
                "prs_merged": r["prs_merged"],
                "email": r["contact"]["email"],
                "linkedin": r["contact"]["linkedin"],
                "twitter": r["contact"]["twitter"],
                "blog": r["contact"]["blog"],
                "portfolio": r["contact"]["portfolio"],
                "github": r["profile_url"],
                "spam_flags": ", ".join(r["spam_flags"])
            })
    print(f"\n📊 Exported {len(results)} candidates to {filename}")

def export_json(results, filename="candidates.json"):
    """Export results to JSON."""
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\n📊 Exported {len(results)} candidates to {filename}")

def export_custom(results, template_str, filename="candidates.txt"):
    """Export results using a custom template string.
    
    Available placeholders:
    {name}, {login}, {score}, {hire_signal}, {spam_risk},
    {email}, {linkedin}, {twitter}, {blog}, {portfolio}, {github},
    {commits}, {prs}, {flags}
    """
    with open(filename, "w", encoding="utf-8") as f:
        for r in sorted(results, key=lambda x: -x["score"]):
            line = template_str.format(
                name=r["name"],
                login=r["login"],
                score=r["score"],
                hire_signal=r["hire_signal"],
                spam_risk=r["spam_risk"],
                email=r["contact"]["email"],
                linkedin=r["contact"]["linkedin"],
                twitter=r["contact"]["twitter"],
                blog=r["contact"]["blog"],
                portfolio=r["contact"]["portfolio"],
                github=r["profile_url"],
                commits=r["commits_analyzed"],
                prs=r["prs_merged"],
                flags=", ".join(r["spam_flags"])
            )
            f.write(line + "\n")
    print(f"\n📊 Exported {len(results)} candidates to {filename}")

# ─── CLI ───────────────────────────────────────────────────────────────

def print_usage():
    print("""Usage:
  python candidate_finder.py repo <owner/repo> [options]
  python candidate_finder.py users <username1> <username2> ... [options]
  python candidate_finder.py find-by-code <keyword> [options]

Options:
  --format <format>     Output format: table (default), csv, json, custom
  --output <filename>   Output filename (default depends on format)
  --template <string>   Custom template for --format custom
  --include-pinned      Include pinned repos READMEs for contact extraction
  --language <lang>     Filter code search by language (for find-by-code)
  
Spam Filter Options (prefix with --no- to disable):
  --ai-spam             Detect AI-generated commits (default: on)
  --auto-prs            Detect auto PR bots like Dependabot (default: on)
  --auto-commits        Detect auto-commits from CI (default: on)
  --git-farming         Detect git farming behavior (default: on)
  --burst-uploads       Detect burst commit uploads (default: on)
  --trivial-prs         Detect trivial PR spam (default: on)
  --hacktoberfest       Detect Hacktoberfest spam (default: on)
  --follower-farming    Detect following bot / social manipulation (default: on)
  --repo-farming        Detect mass repo creation for stats (default: on)
  --fork-farming        Detect forks of popular repos without contribution (default: on)
  --template-spam       Detect template-generated READMEs and projects (default: on)

Examples:
  # Evaluate repo contributors, export as CSV
  python candidate_finder.py repo cloudflare/agents --format csv --output results.csv
  
  # Evaluate users with custom spam filters
  python candidate_finder.py users <username1> <username2> --no-auto-prs --no-hacktoberfest
  
  # Export with custom template
  python candidate_finder.py users <username> --format custom --template "{name} ({login}) - {email} - {linkedin}" --output contacts.txt
  
  # Find candidates by code pattern
  python candidate_finder.py find-by-code "redis cluster" --language python --format json
""")

def parse_args(args):
    mode = None
    targets = []
    format_type = "table"
    output_file = None
    template_str = None
    include_pinned = False
    language = None
    spam_filters = DEFAULT_SPAM_FILTERS.copy()
    
    i = 0
    while i < len(args):
        arg = args[i]
        
        if arg == "repo" and mode is None:
            mode = "repo"
        elif arg == "users" and mode is None:
            mode = "users"
        elif arg == "find-by-code" and mode is None:
            mode = "find-by-code"
        elif arg == "--format":
            i += 1
            if i < len(args):
                format_type = args[i]
        elif arg == "--output":
            i += 1
            if i < len(args):
                output_file = args[i]
        elif arg == "--template":
            i += 1
            if i < len(args):
                template_str = args[i]
        elif arg == "--include-pinned":
            include_pinned = True
        elif arg == "--language":
            i += 1
            if i < len(args):
                language = args[i]
        elif arg.startswith("--no-"):
            filter_name = arg[5:].replace("-", "_")
            if filter_name in spam_filters:
                spam_filters[filter_name] = False
            elif filter_name == "hacktoberfest":
                spam_filters["hacktoberfest_spam"] = False
        elif arg.startswith("--") and arg[2:] in [k.replace("_", "-") for k in spam_filters.keys()]:
            filter_name = arg[2:].replace("-", "_")
            spam_filters[filter_name] = True
        elif not arg.startswith("--"):
            if mode:
                targets.append(arg)
        
        i += 1
    
    return mode, targets, format_type, output_file, template_str, include_pinned, language, spam_filters

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print_usage()
        sys.exit(1)
    
    mode, targets, format_type, output_file, template_str, include_pinned, language, spam_filters = parse_args(sys.argv[1:])
    
    if not mode or not targets:
        print_usage()
        sys.exit(1)
    
    results = []
    
    if mode == "repo":
        repo = targets[0]
        logins = find_candidates_in_repo(repo)
        print(f"Found {len(logins)} contributors in {repo}")
        for login in logins:
            results.append(evaluate_candidate(login, spam_filters, include_pinned))
    
    elif mode == "users":
        for login in targets:
            results.append(evaluate_candidate(login, spam_filters, include_pinned))
    
    elif mode == "find-by-code":
        keyword = targets[0]
        print(f"\n🔍 Searching for candidates who wrote: '{keyword}'")
        candidates = find_candidates_by_code(keyword, language=language, limit=30)
        print(f"Found {len(candidates)} candidates\n")
        for candidate in candidates:
            print(f"  @{candidate['login']} - {candidate['repo']}")
            print(f"    Matches: {len(candidate['matches'])} files")
            for match in candidate['matches'][:3]:
                print(f"      - {match['path']}")
        sys.exit(0)
    
    # Export based on format
    if format_type == "table":
        print_report(results)
    elif format_type == "csv":
        export_csv(results, output_file or "candidates.csv")
    elif format_type == "json":
        export_json(results, output_file or "candidates.json")
    elif format_type == "custom":
        if not template_str:
            print("Error: --template required for custom format")
            sys.exit(1)
        export_custom(results, template_str, output_file or "candidates.txt")
    else:
        print(f"Unknown format: {format_type}")
        print_usage()
        sys.exit(1)

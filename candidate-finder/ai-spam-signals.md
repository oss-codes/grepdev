# AI Spam Detection Reference

## Configurable Filters

All spam filters are **configurable** via CLI flags. Default: all enabled.

| Filter | Flag | What It Detects |
|--------|------|----------------|
| AI Spam | `--no-ai-spam` | Copilot/AI-generated commits |
| Auto PRs | `--no-auto-prs` | Dependabot, Renovate, Snyk auto-PRs |
| Auto Commits | `--no-auto-commits` | CI auto-commits (Actions, pre-commit) |
| Git Farming | `--no-git-farming` | Mass trivial commits to own repos |
| Burst Uploads | `--no-burst-uploads` | >20 commits in a single day |
| Trivial PRs | `--no-trivial-prs` | PRs with <5 lines changed |
| Hacktoberfest | `--no-hacktoberfest` | Hacktoberfest repo padding |
| Follower Farming | `--no-follower-farming` | Following bot / social manipulation |
| Repo Farming | `--no-repo-farming` | Mass repo creation to pad profile |
| Fork Farming | `--no-fork-farming` | Forking popular repos without contribution |
| Template Spam | `--no-template-spam` | Template-generated READMEs and boilerplate projects |

---

## 1. AI-Generated Commits (`ai_spam`)

### Copilot-Authored Commits
- Commit trailer: `Co-authored-by: GitHub Copilot <copilot@github.com>`
- Author name pattern in API: contains "copilot" or "github-actions"

### Claude Code / Devin PRs
- PR author is a bot user (`.type == "Bot"` in GitHub API)
- Commit author name matches: `claude|devin|copilot|coderabbit|sweep`

### Uniform AI Commit Style (flag if >60% match)
```
^(feat|fix|chore|docs|refactor|style|test): .+
^(Add|Update|Remove|Fix|Improve) [A-Z]
Messages ending in " for better [noun]" / " to improve [noun]"
```

---

## 2. Auto PR Bots (`auto_prs`)

Detects PRs from known automation bots. Bot authors:
```
dependabot, renovate, snyk, allcontributors, imgbot, stale
```

Flag if >50% of merged PRs are from these bot accounts.

---

## 3. Auto Commits (`auto_commits`)

Detects CI-generated commits. Patterns in commit messages:
```
github actions, auto-commit, autocommit, pre-commit, husky,
lint-staged, update snapshot, update lockfile,
bump version, version bump, ci:, ci(
```

Flag if >40% of commits match these patterns.

---

## 4. Git Farming (`git_farming`)

### Trivial Commits
Commit messages indicating low-effort farming:
```
update readme, update readme.md, minor fix, typo, formatting,
wip, work in progress, test commit, testing
```

Flag `TRIVIAL_COMMITS` if >40% match.

### Own-Repo Only
Flag `OWN_REPO_ONLY` if >80% of commits are only to repos the user owns.
Real developers contribute to external projects.

### Typo-Fix Farming
Flag `TYPO_FIX_FARMING` if >50% of PRs are single-line changes (1 addition + 1 deletion).
Common pattern: mass typo-fix PRs across many repos for green squares.

---

## 5. Burst Uploads (`burst_uploads`)

```python
# Group commits by day, flag if >20 commits in any single day
# AND those commits span multiple repos (mass-portfolio-building)
daily_commits = Counter(commit.date for commit in commits)
if max(daily_commits.values()) > 20 and len(repos_in_burst) > 3:
    flags.append("BURST_UPLOAD")
```

---

## 6. Trivial PRs (`trivial_prs`)

Flag if >50% of merged PRs have:
- Only 1 file changed
- <5 lines added
- State = "MERGED"

---

## 7. Hacktoberfest Spam (`hacktoberfest_spam`)

Known low-bar repos used for padding:
- Any repo with topic `hacktoberfest` + PR merged within 1 hour
- Repos named `*-practice`, `*-learning`, `*-tutorial`
- PRs that only fix typos, add names to README, or add themselves to contributor lists

Flag if >50% of PRs are to hacktoberfest repos or mention hacktoberfest.

---

## 8. Follower Farming (`follower_farming`)

Detects artificial follower inflation via mass-following bots.

### Tiers

```python
following = profile.get("following", 0)
followers = profile.get("followers", 0)
ratio = following / max(followers, 1)

if following > 10000 and ratio > 10:
    flags.append("EXTREME_FOLLOW_BOT")
elif following > 5000 and ratio > 8:
    flags.append("FOLLOW_BOT")
elif following > 1000 and ratio > 5:
    flags.append("FOLLOWER_FARMING")
```

### Why It Matters
Genuine developers typically have balanced ratios. Mass-following to get reciprocal follows is a common profile-padding tactic.

---

## 9. Repo Farming (`repo_farming`)

Detects mass repository creation to inflate public repo count.

### Heuristics

```python
public_repos = profile.get("public_repos", 0)
age_months = max(1, account_age_in_months)
age_years = age_months / 12
repos_per_month = public_repos / age_months
total_stars = sum(r.get("stargazers_count", 0) for r in repos)
avg_stars = total_stars / max(1, len(repos))
own_repos = [r for r in repos if not r.get("fork", False)]
fork_repos = [r for r in repos if r.get("fork", False)]

# Age-weighted: only flag young accounts or extreme creation rates
if public_repos > 200 and avg_stars < 3:
    if age_years < 3 or repos_per_month > 20:
        flags.append("MASS_LOW_QUALITY_REPOS")

if public_repos > 100 and age_months < 12 and repos_per_month > 15:
    flags.append("REPO_FARMING")

# Age-weighted: established accounts (5+ years) accumulate forks naturally
if len(fork_repos) > 50 and len(fork_repos) / max(1, len(repos)) > 0.6:
    if age_years < 5:
        # For younger accounts, check if they have commits to forked repos
        work_forks = _count_work_forks(fork_repos, commits)
        if work_forks / len(fork_repos) < 0.3:
            flags.append("FORK_COLLECTION")
```

### Why It Matters
Creating hundreds of repos in a few months — especially low-quality forks and tutorial projects — is a classic signal of profile farming. However, established developers (5+ years) naturally accumulate many repos and forks over time. The age-weighted thresholds prevent false positives on senior engineers.

---

## 10. Fork Farming (`fork_farming`)

Detects forking popular repositories without contributing meaningful code.

### Heuristics

```python
forks = [r for r in repos if r.get("fork", False)]

# Check if forks are work-related (user has commits to them)
work_forks = _count_work_forks(forks, commits)

# If >50% of forks have commits from user, they're likely work forks
if work_forks / len(forks) > 0.5:
    return []  # No flags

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
```

### Why It Matters
Forking dozens of trending repos (roadmaps, tutorials, guides) without changes signals collection behavior, not development. However, established developers accumulate forks naturally over time for work projects. The work fork detection and age-weighted thresholds prevent false positives.

---

## 11. Template Spam (`template_spam`)

Detects profile READMEs and projects generated from templates without meaningful customization.

### Heuristics

**README Generator Detection:**
```python
readme_generators = [
    "rahuldkjain/github-profile-readme-generator",
    "abhisheknaiidu/awesome-github-profile-readme",
]

for generator in readme_generators:
    if generator in readme.lower():
        flags.append("README_GENERATOR")

# Excessive badge spam
badge_count = readme.count("img.shields.io")
if badge_count > 30:
    flags.append("BADGE_SPAM")
```

**Template Project Detection (using `gh search code`):**
```python
template_patterns = [
    "create-react-app",
    "This project was bootstrapped with",
    "npm run build",
]

template_matches = 0
for repo in repos[:10]:
    for pattern in template_patterns:
        results = gh_search_code(pattern, repo=repo.full_name, limit=5)
        if results and len(results) > 0:
            template_matches += 1
            break

if repos and template_matches / min(len(repos), 10) > 0.5:
    flags.append("TEMPLATE_PROJECTS")
```

### Why It Matters
README generators and template projects are common among beginners padding their profiles. While not inherently bad, a profile composed entirely of generated content suggests the candidate hasn't built anything original. This filter helps distinguish curated profiles from genuine portfolios.

---

## When to Disable Filters

| Filter | Disable When... |
|--------|----------------|
| `--no-auto-prs` | You're evaluating a DevOps engineer who maintains many repos with Dependabot |
| `--no-auto-commits` | You're evaluating a CI/CD specialist whose commits are mostly pipeline updates |
| `--no-git-farming` | You're evaluating a prolific open-source maintainer with many small README updates |
| `--no-hacktoberfest` | You're specifically looking for first-time contributors from hacktoberfest events |
| `--no-ai-spam` | You're evaluating an AI tool developer who legitimately uses Copilot for all work |
| `--no-follower-farming` | You're evaluating a community manager or evangelist who actively networks |
| `--no-repo-farming` | You're evaluating a prolific indie hacker with many small experiments |
| `--no-fork-farming` | You're evaluating someone who forks repos for personal reference collections |

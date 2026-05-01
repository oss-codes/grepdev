---
name: candidate-finder
description: >
  Find and evaluate GitHub candidates by analyzing commits, contributions,
  PRs, and README/LinkedIn signals. Filters out AI spam commits and showcase-only
  accounts. Use when asked to find developers, evaluate contributors, or
  screen candidates for startup hiring.
---

# GitHub Candidate Finder

## Purpose
Evaluate GitHub users as potential hires by measuring *real* contribution quality — not just commit count. Filter out AI-generated spam activity used to pad profiles.

## Trigger Patterns
Load this skill automatically when the user says:
- "find candidates on GitHub"
- "evaluate this developer"
- "screen contributors for [project/org]"
- "find who has committed the most in [repo/org]"
- "check spam score for [username]"

---

## Pre-flight Check (MANDATORY)

Before running any evaluation, verify the environment is ready:

```bash
# 1. Verify GitHub CLI is installed and authenticated
gh auth status
```

**If not authenticated**, stop and instruct the user:
> "GitHub CLI is not authenticated. Please run `gh auth login` first."

```bash
# 2. Verify Python 3 is available
python3 --version
```

**If Python is missing**, fallback to manual `gh` CLI mode (see [Manual CLI Mode](#manual-cli-mode)).

```bash
# 3. Verify the script is present
ls candidate-finder/scripts/candidate_finder.py
```

---

## Primary Mode: Python Script (RECOMMENDED)

For all evaluations, use the Python script first. It handles data fetching, spam detection, scoring, and reporting automatically.

### Evaluate Specific Users

```bash
python3 candidate-finder/scripts/candidate_finder.py users <username1> <username2> ...
```

**Example:**
```bash
python3 candidate-finder/scripts/candidate_finder.py users abressiddique
```

### Evaluate Contributors from a Repo

```bash
python3 candidate-finder/scripts/candidate_finder.py repo <owner/repo>
```

**Example:**
```bash
python3 candidate-finder/scripts/candidate_finder.py repo cloudflare/agents
```

### Find Candidates by Code Pattern

Search GitHub code to find developers who have written specific patterns. This is useful when you need candidates with experience in specific technologies or algorithms.

```bash
python3 candidate-finder/scripts/candidate_finder.py find-by-code "<keyword>" [options]
```

**Options:**
- `--language <lang>` — Filter by programming language (e.g., `python`, `javascript`, `rust`)

**Example:**
```bash
# Find developers who implemented Redis clustering in Python
python3 candidate-finder/scripts/candidate_finder.py find-by-code "redis cluster" --language python

# Find developers who wrote custom React hooks
python3 candidate-finder/scripts/candidate_finder.py find-by-code "useEffect" --language typescript
```

**How it works:** Uses `gh search code` to find repositories containing the keyword, then aggregates by author to identify candidates. Returns login, repository, and matching file paths.

### Export Formats

```bash
# JSON (default for programmatic use)
python3 candidate-finder/scripts/candidate_finder.py users <username> --format json --output results.json

# CSV (default for spreadsheet use)
python3 candidate-finder/scripts/candidate_finder.py users <username> --format csv --output results.csv

# Custom template (e.g., for recruiter outreach)
python3 candidate-finder/scripts/candidate_finder.py users <username> --format custom \
  --template "{name}|{email}|{linkedin}|{portfolio}|{github}" \
  --output outreach.csv
```

### Disable Filters (Optional)

All spam filters are enabled by default. Disable specific ones based on role context:

```bash
# Example: Evaluate a DevOps engineer (allow auto-PRs and auto-commits)
python3 candidate-finder/scripts/candidate_finder.py users <username> --no-auto-prs --no-auto-commits

# Example: Evaluate a community manager (allow follower farming detection)
python3 candidate-finder/scripts/candidate_finder.py users <username> --no-follower-farming
```

### Full Spam Filter Reference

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

### When to Disable Filters

| Filter | Disable When... |
|--------|----------------|
| `--no-auto-prs` | Evaluating a DevOps engineer who maintains many repos with Dependabot |
| `--no-auto-commits` | Evaluating a CI/CD specialist whose commits are mostly pipeline updates |
| `--no-git-farming` | Evaluating a prolific open-source maintainer with many small README updates |
| `--no-hacktoberfest` | Specifically looking for first-time contributors from hacktoberfest events |
| `--no-ai-spam` | Evaluating an AI tool developer who legitimately uses Copilot for all work |
| `--no-follower-farming` | Evaluating a community manager or evangelist who actively networks |
| `--no-repo-farming` | Evaluating a prolific indie hacker with many small experiments |
| `--no-fork-farming` | Evaluating someone who forks repos for personal reference collections |
| `--no-template-spam` | Evaluating a beginner who used README generators while learning |

---

## Understanding the Output

### Score Breakdown (0-100)

The script automatically calculates a score based on:

| Factor | Weight | Signal |
|--------|--------|--------|
| Commit history depth | +25 | Years active, natural gaps |
| Cross-org contributions | +20 | Contributed to repos they don't own |
| PR quality | +20 | Non-trivial diffs, review cycles |
| LinkedIn presence | +10 | Found in README/bio |
| Community signals | +15 | Followers, issues closed, reviews given |
| Stars on own work | +10 | Others found their work useful |
| AI spam flags | −8 each | Subtract per red flag hit |
| Established developer bonus | +up to 16 | Account age >5 years + high-impact commits |

**Established Developer Bonus**: Accounts older than 5 years with commits to repos with >1000 stars receive a bonus that can offset up to 50% of spam penalties. This prevents senior maintainers from being incorrectly downgraded due to natural commit patterns (e.g., committing primarily to their own major projects).

### Hire Signal Thresholds

| Score | Signal | Meaning |
|-------|--------|---------|
| ≥ 70 | **YES** | Strong candidate, proceed to interview |
| 45-69 | **MAYBE** | Borderline, manual review recommended |
| < 45 | **NO** | High spam risk or weak signals, likely skip |

### Spam Risk Levels

| Flags | Risk | Action |
|-------|------|--------|
| 0 | LOW | Genuine candidate |
| 1-2 | MEDIUM | Some flags, investigate further |
| 3+ | HIGH | Likely spam/farming, strong caution |

### Common Spam Flags

| Flag | What It Means |
|------|--------------|
| `OWN_REPO_ONLY` | 95%+ commits are only to their own repos — no external collaboration (exempt if commits to repos >1000 stars) |
| `EXTREME_FOLLOW_BOT` | Following >10k with ratio >10:1 — clear bot behavior |
| `FORK_COLLECTION` | >50 forks making up 60%+ of all repos (only for accounts <5 years old) |
| `TRIVIAL_COMMITS` | >40% commits are "update readme", "typo", "wip" |
| `BURST_UPLOAD` | >20 commits in a single day |
| `UNIFORM_AI_COMMIT_STYLE` | >60% commits match AI-generated patterns |
| `FORK_FARMING` | >20 forks with 80%+ having 0 stars (adjusted to 100 forks / 95% for accounts >5 years) |
| `MASS_LOW_QUALITY_REPOS` | >200 repos with avg stars <3 (only for accounts <3 years old) |
| `REPO_FARMING` | >100 repos in <12 months with >15 repos/month creation rate |
| `README_GENERATOR` | Profile README created with a generator tool (e.g., rahuldkjain/github-profile-readme-generator) |
| `BADGE_SPAM` | >30 shields.io badges in profile README |
| `TEMPLATE_PROJECTS` | >50% of repos contain boilerplate/template code (create-react-app, etc.) |

---

## Manual CLI Mode (Fallback)

Use manual `gh` CLI commands **only** when:
1. The Python script is missing or fails
2. You need a custom query not supported by the script
3. You want to inspect raw data before running the script

### Per-Candidate Checks

**A. Profile & README scan**
```bash
gh api /users/{login} --jq '{
  name, login, bio, company, blog, twitter_username,
  public_repos, followers, following, created_at
}'

gh api /repos/{login}/{login}/readme --jq '.content' | base64 -d 2>/dev/null || echo "No profile README"
```

**B. Contribution volume & spread**
```bash
gh api /users/{login}/repos --jq '[.[] | {name, full_name, stargazers_count, language, fork}] | sort_by(-.stargazers_count) | .[:15]'

gh api /users/{login}/events --jq 'group_by(.type) | map({type: .[0].type, count: length}) | sort_by(-.count)'
```

**C. PR quality check**
```bash
gh search prs --author {login} --merged --limit 30 \
  --json title,body,repository,createdAt,commentsCount \
  | jq '[.[] | {
    title, repo: .repository.fullName, date: .createdAt,
    comments: .commentsCount,
    body_length: (.body // "" | length)
  }]'`
```

**D. Commit message quality**
```bash
gh search commits --author {login} --limit 50 \
  --json commit,repository \
  | jq '[.[] | {msg: .commit.message, repo: .repository.fullName}]'
```

---

## Dependencies

- [GitHub CLI](https://cli.github.com/) (`gh`) authenticated via `gh auth login`
- Python 3.8+ (for the script)
- `jq` (for manual CLI mode)

---

## References

- `candidate-finder/scripts/candidate_finder.py` — Standalone Python implementation
- `candidate-finder/ai-spam-signals.md` — Full detection heuristics, regex patterns, and threshold explanations

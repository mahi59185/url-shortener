# Project Notes

## M0 — Setup

Status: Completed.

### Decisions

- Repository root: `D:\mahesh official\project FFFF`
- M0 creates repository setup and project documentation only.
- M1 will use SQLAlchemy 2.0 with synchronous SQLite and `DATABASE_URL`.
- Alembic will manage schema migrations from M1.
- M1 will not implement authentication; `links.user_id` will remain nullable.
- M2 will switch the database connection from SQLite to PostgreSQL through `DATABASE_URL`.
- M1 dependencies will use pinned `requirements.txt` and `requirements-dev.txt` files.
- Ruff and pytest configuration may live in `pyproject.toml`.

### Exact run commands

Initialize the repository:

```powershell
Set-Location -LiteralPath "D:\mahesh official\project FFFF"
git init
```

Verify M0:

```powershell
Set-Location -LiteralPath "D:\mahesh official\project FFFF"
git status
git --no-pager log -1
Test-Path "D:\mahesh official\project FFFF\PROJECT_BRIEF.md"
Test-Path "D:\mahesh official\project FFFF\RULES.md"
Test-Path "D:\mahesh official\project FFFF\.env.example"
Test-Path "D:\mahesh official\project FFFF\.gitignore"
Test-Path "D:\mahesh official\project FFFF\NOTES.md"
```

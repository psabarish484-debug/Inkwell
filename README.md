# NEXLOG — Ideas, compiled.

A developer-first publishing platform built with **Python + Flask**. Write posts in Markdown with live server-rendered preview, keep private drafts, publish to a public feed, and talk it through in threaded comments — all wrapped in a dark, animated “living network” interface.

> **Live demo account:** `demo` / `demo1234` (or `demo@nexlog.dev`). It owns published posts, a private draft and comments so you can try every feature immediately.
>
> **Live site:** [inkwell-pearl-two.vercel.app](https://inkwell-pearl-two.vercel.app) · **Source:** [github.com/psabarish484-debug/Inkwell](https://github.com/psabarish484-debug/Inkwell)

---

## Highlights

- **Polished tech-styled UI** — custom dark design system (CSS variables, glass panels, neon signal accents, grid/aurora layers), fully responsive from 360 px phones to wide desktops, accessible focus states and `prefers-reduced-motion` support.
- **Animated background that means something** — a canvas mesh of drifting nodes, signal pulses travelling along links and slowly rising code glyphs from the project’s own vocabulary. It reacts to the pointer, pauses on hidden tabs and stops for reduced-motion users. Layered CSS aurora, technical grid and scanline overlay sit behind every page.
- **Live activity, not fake numbers** — the header strip, hero terminal, “Network pulse” list and network metrics poll the real `/api/activity` and `/api/stats` endpoints every 20 seconds (and when the tab regains focus), with skeleton loaders, ticker rotation and a UTC clock.
- **Full authentication** — session login with `scrypt` password hashing, HttpOnly + SameSite cookies, optional 30-day “remember me”, open-redirect protection for `next` URLs, CSRF protection on every form and write request.
- **Post management** — create, read, update and delete posts from a single Markdown editor; drafts are private to their author; slugs stay stable after publishing; tags are normalized and de-duplicated.
- **Markdown editor** — Write/Preview tabs, formatting toolbar, word count and reading time, debounced preview rendered **server-side**, live card preview, cover URL preview, suggested tags, publish/draft switch and local autosave (restorable local draft for new posts).
- **Comments** — post, edit and delete your own comments directly under a post; server-side length validation, optimistic UI states, empty/error states with retry.
- **REST API** — clean JSON endpoints for posts, comments, markdown, activity and stats; consistent `{ "error": ..., "errors": { field: message } }` validation envelope and proper `401`/`403`/`404` semantics.
- **Safety by default** — Markdown is rendered with an allowlist sanitizer (Bleach), raw HTML is stripped/escaped, link/image URLs are protocol-checked, comments are only ever inserted as text, and a strict Content-Security-Policy with no inline scripts is sent on every response.
- **Demo seed** — a fresh database is seeded with 6 writers, 9 posts (8 published + 1 draft owned by `demo`), 16 comments and 16 tags so nothing looks empty.

---

## Tech stack

| Layer | Choice |
| --- | --- |
| Language | Python 3.12+ (developed on 3.14) |
| Web framework | Flask 3.1 |
| ORM / database | Flask-SQLAlchemy + SQLite (Postgres supported through `DATABASE_URL`) |
| Auth | Flask-Login + Werkzeug password hashing |
| Forms / CSRF | Flask-WTF |
| Markdown | Python-Markdown (extra, codehilite, toc, sane_lists) + Pygments + Bleach |
| Front-end | Jinja2 templates, hand-written CSS, vanilla JavaScript (no build step) |
| Tests | pytest (51 tests) |

---

## Run locally

```powershell
# from the project folder
.\.venv\Scripts\Activate.ps1        # or create it: python -m venv .venv
pip install -r requirements-dev.txt
python run.py
```

Open <http://127.0.0.1:5000>.

No `.env` is required for local development. Copy `.env.example` to `.env` if you want to customise `SECRET_KEY`, `FLASK_DEBUG` or `DATABASE_URL`.

Useful commands:

```powershell
python run.py                                  # dev server on port 5000
flask --app run.py run --debug                 # reloader + debugger
flask --app run.py seed-demo --reset           # wipe and reseed demo content
python -m pytest -q                            # run the test suite
```

The SQLite database lives at `instance/nexlog.db` and is created + seeded automatically on first start. Both the database and `.env` are git-ignored.

---

## Project layout

```text
project4/
├── run.py                      # local entry point (python run.py)
├── wsgi.py                     # Vercel WSGI entry point (exports app)
├── vercel.json                 # Vercel function bundle configuration
├── requirements.txt            # runtime dependencies (pinned)
├── requirements-dev.txt        # runtime + pytest
├── .env.example
├── app/
│   ├── __init__.py             # app factory, DB selection, error pages, CSP/security headers, CLI
│   ├── extensions.py           # db, login_manager, csrf
│   ├── models.py               # User, Post, Tag, Comment
│   ├── utils.py                # slugs, Markdown + sanitizer, tags, URL safety, stats
│   ├── auth.py                 # /login /register /logout pages + /api/auth/*
│   ├── pages.py                # server-rendered pages
│   ├── api.py                  # /api/posts, /api/comments, /api/activity, /api/stats ...
│   ├── seed.py                 # deterministic demo content
│   ├── templates/              # base + pages + partials/macros.html
│   └── static/
│       ├── css/style.css       # full design system
│       ├── js/early.js         # reveal-on-scroll hook (blocking, tiny)
│       ├── js/background.js    # animated canvas network
│       ├── js/app.js           # API client, toasts, confirm dialog, reveal, live polling
│       ├── js/post.js          # post page comments UI
│       ├── js/editor.js        # editor toolbar, preview, draft autosave
│       └── img/                # favicon + generated SVG cover art
└── tests/                      # auth, posts, comments, pages/security/seed tests
```

---

## Routes

### Pages

| Route | Access | Description |
| --- | --- | --- |
| `/` | public | Hero, live terminal, latest published posts, live pulse + metrics |
| `/explore` | public | Search (`?q=`), tag filter (`?tag=`), pagination (`?page=`) |
| `/posts/<slug>` | public / owner for drafts | Article, table of contents, author card, related posts, comments |
| `/authors/<username>` | public | Writer profile and published posts (case-insensitive) |
| `/login`, `/register` | guests | Auth pages (redirect signed-in users) |
| `/write` | login | New post editor |
| `/posts/<slug>/edit` | owner | Edit an existing post or draft |
| `/dashboard` | login | Metrics + all of your posts incl. drafts |
| `/healthz` | public | Database health probe |

### JSON API

All write endpoints require the session cookie (and `X-CSRFToken` when CSRF is enabled; the front-end reads it from `<meta name="csrf-token">`). Errors look like `{"error": "Please fix the highlighted fields.", "errors": {"title": "Title must be 3–140 characters."}}`.

| Method + path | Auth | Body / query | Success response |
| --- | --- | --- | --- |
| `GET /api/posts` | – | `?q=&tag=&page=&per_page=` (per_page ≤ 12) | `{items, page, pages, per_page, total, has_next, has_prev}` (published only, no `content`) |
| `GET /api/posts/mine` | login | – | `{items}` — all of your posts incl. drafts |
| `GET /api/posts/<slug>` | – / owner | – | `{post}` (drafts → 404 unless owner) |
| `POST /api/posts` | login | `{title, content, excerpt?, tags?, cover_image?, published?}` | `201 {post}` |
| `PATCH /api/posts/<slug>` | owner | any subset of the same fields | `{post}` |
| `DELETE /api/posts/<slug>` | owner | – | `{ok: true, message}` (comments cascade) |
| `GET /api/posts/<slug>/comments` | – / owner | – | `{items, total}` |
| `POST /api/posts/<slug>/comments` | login | `{body}` (≤ 2000 chars, published posts only) | `201 {comment}` |
| `PATCH /api/comments/<id>` | comment owner | `{body}` | `{comment}` with `edited: true` |
| `DELETE /api/comments/<id>` | comment owner | – | `{ok: true, message}` |
| `POST /api/markdown` | login | `{content}` | `{html}` — sanitized + highlighted preview |
| `GET /api/activity` | – | `?limit=` (1–12, default 8) | `{items: [{id, type, actor, message, target, slug, snippet?, timestamp}], generated_at}` |
| `GET /api/stats` | – | – | `{posts, comments, writers, views, tags, generated_at}` |
| `POST /api/auth/register` | – | `{username, email, password, confirm_password, display_name?}` | `201 {user}` |
| `POST /api/auth/login` | – | `{identifier, password, remember?}` | `{user}` |
| `POST /api/auth/logout` | – | – | `{ok: true, message}` |
| `GET /api/auth/me` | login | – | `{user}` |

Validation rules: title `3–140` chars, content `20–30000` chars, excerpt ≤ `280` chars (auto-generated from Markdown when blank), up to `5` tags of ≤ `24` chars each, cover image must be an `http(s)` URL or a `/static/…` path, `published` must be a boolean (defaults to `true`). Usernames are `3–24` letters/digits/underscores; passwords are `8–128` chars.

---

## Hidden control room

NEXLOG ships with a private operator console at `/ops-23/` that has full override over every post, comment and writer account. It is deliberately **not linked anywhere in the public UI**.

- **Open it**: on any public page, press `2` then `3` (within 1.5 seconds, outside form fields). You can also visit `/ops-23/` directly. There is no visible button, menu entry or mention in the public markup.
- **Unlock it**: credentials come from environment variables, separate from normal writer accounts — `ADMIN_USERNAME` (default `admin`) and `ADMIN_PASSWORD`. If `ADMIN_PASSWORD` is unset the console stays locked. Five bad attempts throttle the session for 5 minutes; unlocked sessions last 8 hours.
- **What it can do**:
  - **Overview** — totals for posts, drafts, accounts, comments, tags and reads, latest posts, recent comments and most-read posts.
  - **Posts** — search/filter all posts and drafts, create posts as any author, edit every field (title, slug, excerpt, Markdown body, tags, cover, author), publish/unpublish with one click, preview drafts on the real article layout, and delete posts (comments cascade; orphan tags are cleaned up).
  - **Comments** — search every comment by body, author or post title, edit the body, delete permanently.
  - **Users** — search accounts, create writer accounts, edit profiles, reset passwords, and delete an account together with all posts and comments it authored (the last remaining account cannot be deleted).
- **Hardening**: every state-changing form is CSRF-protected, all admin responses send `Cache-Control: no-store` and `X-Robots-Tag: noindex, nofollow, noarchive`, and destructive buttons ask for confirmation. The unlocked state is stored in the signed session, not in the database.

Set both variables locally in `.env` and on Vercel (`vercel env add ADMIN_USERNAME production`, `vercel env add ADMIN_PASSWORD production`).

---

## Security notes

- **CSP**: `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; img-src 'self' data: https:; font-src 'self' https://fonts.gstatic.com; connect-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`. No inline `<script>` or inline event handlers exist in any template; all behaviour lives in `app/static/js/*.js`.
- Also sends `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin` and a restrictive `Permissions-Policy`.
- **XSS**: Markdown is rendered with `bleach.clean(..., strip=True)` against a tag/attribute allowlist, allowing only `http`, `https` and `mailto` URLs; raw HTML is removed or turned into inert text. Titles, excerpts, tag names, comments and profile fields are inserted through Jinja autoescaping or `textContent`/DOM APIs — never `innerHTML` with user data.
- **CSRF**: Flask-WTF protects every state-changing request; API calls send the token via the `X-CSRFToken` header and failures return JSON `400`. Token lifetime is 8 hours (`WTF_CSRF_TIME_LIMIT=28800` seconds — note this must be an integer for Flask-WTF 1.3 / itsdangerous 2.2).
- **Sessions**: `nexlog_session` cookie is HttpOnly, SameSite=Lax and `Secure` when running on Vercel or with `FLASK_ENV=production`.
- **Open redirects**: `next` targets must be relative paths starting with a single `/` (no `//`, no backslashes).
- **Secrets**: `SECRET_KEY` falls back to a development value; always set a long random value in production (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).

---

## Tests

```powershell
python -m pytest -q
```

65 tests cover registration/login (forms + API), CSRF enforcement, post CRUD and ownership (`401`/`403`/`404`), draft privacy, validation of every field, Markdown sanitization + highlighting + table wrapper, comment CRUD and permissions, activity/stats shapes, every rendered page, CSP/security headers, error pages, static assets, the demo seed and the hidden control room (no public links, auth/throttle, post/comment/user management, cascade deletes, no-store/noindex headers). Tests use an isolated temporary SQLite file per test.

---

## Deploying to Vercel

The repository ships with `wsgi.py` (which exports the Flask `app`) and `vercel.json`. Vercel's Flask runtime detects `wsgi.py` at the project root and runs the whole application — pages, static files and the JSON API — as one Python serverless function.

The live deployment at [inkwell-pearl-two.vercel.app](https://inkwell-pearl-two.vercel.app) uses a **Neon Postgres** database provisioned from the Vercel Marketplace (free plan). The integration injects `DATABASE_URL` into Production and Preview automatically, and its environment variables are managed in the Vercel dashboard — no credentials live in this repository.

To deploy your own copy:

```powershell
npm install -g vercel          # or use npx vercel
vercel login
vercel link --project inkwell  # create/link your project
vercel integration accept-terms neon --yes
vercel install neon --name inkwell-db --billing-plan free_v3 --no-env-pull
vercel env add SECRET_KEY production   # paste a long random value
vercel --prod
```

`vercel.json` only configures the `wsgi.py` function bundle (`maxDuration` and `excludeFiles` for tests and local junk). No rewrites are needed — Vercel's Flask runtime forwards every path to the WSGI app.

### Database selection

| Situation | Database |
| --- | --- |
| `DATABASE_URL` is set (the live Vercel project, or your own `.env`) | Postgres through `psycopg` — normal `postgres://` and `postgresql://` URLs are rewritten to `postgresql+psycopg://`; a small connection pool with `pool_pre_ping` and recycle is used |
| Local development with no `.env` | `sqlite:///instance/nexlog.db` (auto-created and seeded on first start) |
| Vercel with no `DATABASE_URL` | Ephemeral `sqlite:////tmp/nexlog.db` — works for a quick demo, but writes live only inside one warm instance and vanish when it recycles |

On first boot against any empty database, `create_all()` runs and the demo content is seeded once (`seed_if_empty()`). With the Neon database connected, posts, comments, accounts and edits made on the live site are stored durably in Postgres.

`SECRET_KEY` should always be set in the Vercel project so sessions are signed with a private key. On Vercel, session cookies are marked `Secure` automatically.

---

## Pushing to GitHub

The project lives in [psabarish484-debug/Inkwell](https://github.com/psabarish484-debug/Inkwell).

```powershell
git init -b main
git add .
git commit -m "Build NEXLOG: Flask blogging platform with live network UI"
git remote add origin https://github.com/psabarish484-debug/Inkwell.git
git push -u origin main
```

If pushing from a new machine, sign in first with `gh auth login` (or let Git Credential Manager prompt you), then `git push -u origin main`.

---

## License

Built as a portfolio project. Use it, fork it and ship your own signal.

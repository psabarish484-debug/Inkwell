"""Demo content so a fresh NEXLOG install never looks empty.

The seed is deterministic apart from timestamps, which are relative to the
current time so the live activity feed always shows fresh events.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import Comment, Post, Tag, User, utcnow
from .utils import resolve_tags, slugify

SEED_PASSWORD = "demo1234"

SEED_USERS = [
    {
        "username": "demo",
        "display_name": "Demo Builder",
        "email": "demo@nexlog.dev",
        "bio": "Trying every feature of NEXLOG. Log in as demo / demo1234 to explore the dashboard.",
        "days_ago": 41,
    },
    {
        "username": "nova",
        "display_name": "Nova Lin",
        "email": "nova@nexlog.dev",
        "bio": "Systems engineer. Writing about Python internals, API design and calm infrastructure.",
        "days_ago": 64,
    },
    {
        "username": "kai",
        "display_name": "Kai Patel",
        "email": "kai@nexlog.dev",
        "bio": "Backend developer fascinated by databases, auth and the unglamorous parts that keep products alive.",
        "days_ago": 57,
    },
    {
        "username": "mira",
        "display_name": "Mira Chen",
        "email": "mira@nexlog.dev",
        "bio": "Creative frontend engineer. I make interfaces move with intention, not noise.",
        "days_ago": 49,
    },
    {
        "username": "dev",
        "display_name": "Dev Okafor",
        "email": "dev@nexlog.dev",
        "bio": "Security-minded full-stack builder. I break things carefully so users never have to.",
        "days_ago": 71,
    },
    {
        "username": "sana",
        "display_name": "Sana Ali",
        "email": "sana@nexlog.dev",
        "bio": "Product engineer and occasional designer. Curious about how teams ship better software together.",
        "days_ago": 38,
    },
]

SEED_POSTS = [
    {
        "slug": "designing-a-rest-api-youll-hate-less-in-six-months",
        "title": "Designing a REST API You'll Hate Less in Six Months",
        "author": "nova",
        "tags": ["Python", "API Design", "Backend"],
        "excerpt": "A practical guide to resource-oriented endpoints, boring contracts, and responses that make frontend developers smile.",
        "cover": "/static/img/covers/cover-01.svg",
        "published": True,
        "hours_ago": 3,
        "views": 1284,
        "content": """
Every API starts clean. Then a deadline arrives, a field gets renamed, and six months later the frontend team is afraid to touch the settings page. The difference between an API you tolerate and one you resent is rarely clever architecture. It is a handful of boring decisions made early.

## Model resources, not verbs

If the URL reads like a function call, it will eventually behave like one with hidden side effects. Prefer nouns that a new teammate can guess.

- `GET /api/posts` — list published posts
- `POST /api/posts` — create a post
- `GET /api/posts/:slug` — read one post
- `PATCH /api/posts/:slug` — change only what was sent
- `DELETE /api/posts/:slug` — remove it

The HTTP method already carries the verb. A URL like `/api/getAllPostsNow` simply repeats it and ages badly.

```python
@api_bp.get("/posts")
def list_posts():
    page = max(1, request.args.get("page", 1, type=int) or 1)
    stmt = Post.query.filter(Post.published.is_(True))
    pagination = stmt.order_by(Post.created_at.desc()).paginate(
        page=page, per_page=6, error_out=False
    )
    return jsonify(
        items=[post.to_dict(include_content=False) for post in pagination.items],
        page=pagination.page,
        pages=pagination.pages,
        total=pagination.total,
    )
```

Notice what is missing: no HTML, no session assumptions, and no giant nested object graph. The route returns data plus enough pagination metadata for a client to build controls.

## Make the contract boring

A response shape should be predictable before anyone reads the docs. Pick a convention and keep it everywhere.

| Situation | Status | What the body should contain |
| --- | --- | --- |
| Created | `201` | The created resource |
| Validation failed | `400` | A summary and field-level errors |
| Not logged in | `401` | A short explanation |
| Authenticated, not allowed | `403` | The rule that was violated |
| Missing or private | `404` | Nothing that leaks a draft's existence |

> A good error message tells the client what to do next, not how the database failed.

For validation, I like a stable envelope: `error` for humans and `errors` keyed by field for forms. The editor in NEXLOG can highlight the title field without parsing a sentence.

## Partial updates deserve care

`PATCH` means “change what I sent.” If a key is absent, leave it alone. If a key is present with an empty value, that is an intentional change. Keeping that distinction in one validation function is the difference between a clean editor and a pile of special cases.

## Three rules worth keeping

1. **Never trust the client for permissions.** Checking ownership in the UI is a courtesy; checking it on the server is the control.
2. **Return the resource you changed.** It saves a round trip and keeps the cache honest.
3. **Write one test per rule.** “Another user cannot edit this post” is a contract; test it like one.

Six months from now, nobody will praise your folder structure. They will quietly appreciate that every endpoint behaved exactly as expected. That is the goal.
""",
    },
    {
        "slug": "the-quiet-power-of-sqlite-in-2026",
        "title": "The Quiet Power of SQLite in 2026",
        "author": "kai",
        "tags": ["Databases", "SQLite", "Architecture"],
        "excerpt": "Before you reach for a distributed database, check whether a single well-configured file already solves the problem.",
        "cover": "/static/img/covers/cover-02.svg",
        "published": True,
        "hours_ago": 26,
        "views": 942,
        "content": """
There is a particular kind of confidence in shipping a product whose entire database is one file. Backups become copies. Local development becomes instant. Onboarding a teammate stops being a permissions ritual. SQLite is not a toy; it is a carefully engineered embedded database that happens to fit a surprising number of real products.

## What SQLite actually is

SQLite is not a miniature client-server database. It is a library that reads and writes a single file, with full ACID transactions. There is no network hop between your Python process and the data, which means a simple query can finish in microseconds before your framework has even finished parsing the request.

For a blog, a side project, an internal tool, a small SaaS, or a read-heavy site with modest writes, that trade-off is often excellent.

## Three pragmas worth knowing

```python
from sqlalchemy import event

@event.listens_for(engine, "connect")
def set_sqlite_pragmas(dbapi_connection, _record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA busy_timeout=5000;")
    cursor.close()
```

- **WAL mode** lets readers keep reading while a writer works, which is a huge improvement for web traffic.
- **Foreign keys** are off by default in SQLite. Turning them on keeps your relationships honest.
- **Busy timeout** gives a competing writer a few seconds to finish instead of failing immediately.

## Know the shape of your writes

SQLite allows one writer at a time. If every page view updates a counter, a busy site will queue writes behind writes. There are simple ways around this: batch analytics, write-behind queues, or a hosted database once contention becomes visible.

| Question | SQLite is a great fit when… |
| --- | --- |
| How many writers? | One process, or a few low-frequency ones |
| Where does it run? | One machine, or a platform with persistent storage |
| Read-to-write ratio | High — most requests are reads |
| Team size | Small enough that one file is an advantage |

That last row matters more than benchmarks. A database that needs a dashboard, connection pooling and a monthly invoice should earn its keep.

## What changed my mind about “production ready”

The honest answer is that SQLite is production ready when your deployment is. Serverless platforms with ephemeral filesystems are the catch: a file written during one request may vanish when that instance is recycled. On a VPS, a container with a persistent volume, or a desktop app, SQLite is as real as any other database.

NEXLOG uses SQLite by default for exactly this reason: clone, install, run, and you have a working product. When the traffic or the team outgrows a file, the SQLAlchemy models point at Postgres with an environment variable. The migration is a decision, not a rewrite.

> The best database is the one that lets you spend your attention on the product instead of the plumbing.

Start with the file. Move on when the metrics ask you to.
""",
    },
    {
        "slug": "making-a-background-feel-alive-without-burning-the-gpu",
        "title": "Making a Background Feel Alive Without Burning the GPU",
        "author": "mira",
        "tags": ["Frontend", "Canvas", "UX"],
        "excerpt": "A living background should hint at the product, stay out of the reader's way, and respect people who prefer less motion.",
        "cover": "/static/img/covers/cover-03.svg",
        "published": True,
        "hours_ago": 52,
        "views": 768,
        "content": """
The background you are looking at right now is a small canvas script. Nodes drift, connect when they get close, and occasionally send a pulse along a link. It is meant to feel like a network waking up — a fitting backdrop for a site where people publish and discuss ideas.

It would be easy to make this expensive. Thousands of particles, a blur filter per frame, and a physics engine imported from npm can turn a decorative touch into a space heater. The version here stays light on purpose.

## Draw less than you think

The first optimization is restraint. A few dozen nodes are enough to suggest a network. Connections only need to be computed a handful of times per second, not sixty.

```javascript
function connect(node, other) {
  const dx = node.x - other.x;
  const dy = node.y - other.y;
  const distSq = dx * dx + dy * dy;
  const limit = 150;
  if (distSq > limit * limit) return;

  const alpha = (1 - Math.sqrt(distSq) / limit) * 0.22;
  ctx.strokeStyle = `rgba(56, 232, 255, ${alpha})`;
  ctx.beginPath();
  ctx.moveTo(node.x, node.y);
  ctx.lineTo(other.x, other.y);
  ctx.stroke();
}
```

A squared distance check avoids a square root for every pair. The pair loop runs over 40–70 nodes, which is trivial for any modern device. No external animation library is required.

## Make the motion mean something

Random shapes are decoration. A graph of connected ideas is a metaphor that matches a publishing platform. When a pulse travels between two nodes, it echoes the idea of one post reaching another reader.

Small details sell the concept:

- A faint grid anchors the composition so it never feels like floating confetti.
- The live strip shows real posts and comments, fetched from the same API as the rest of the page.
- Text panels sit on dark glass so the animation never fights the article for contrast.

## Respect the reader

Animated backgrounds can be delightful or hostile. I treat three signals as non-negotiable:

1. **`prefers-reduced-motion`** — draw a single static frame and stop the loop.
2. **Hidden tab** — pause the animation when `document.visibilityState` is not `visible`; nobody is watching, and batteries notice.
3. **Pointer input is optional** — the scene has to feel complete without a mouse hovering over it.

```javascript
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

if (reduceMotion) {
  drawFrame(0);
} else if (!document.hidden) {
  requestAnimationFrame(loop);
}
```

I also cap the device pixel ratio at about 1.75. Retina displays are already sharp; rendering every glow at 3× costs a lot for very little visual gain.

## Keep it behind the content

The rule I repeat most often: if a reader notices the background more than the article, it has failed. Motion belongs behind a layer of contrast, beneath a clear grid, never competing with body text. The network should feel like the room the writing lives in — alive, quiet, and easy to ignore when you are reading.

That is the whole trick. Fewer elements, meaningful motion, and an off switch for anyone who would rather have stillness.
""",
    },
    {
        "slug": "markdown-is-a-contract-rendering-user-content-safely",
        "title": "Markdown Is a Contract: Rendering User Content Safely",
        "author": "dev",
        "tags": ["Security", "Markdown", "Backend"],
        "excerpt": "Markdown feels friendly because it is plain text. The HTML it produces is still code you are about to serve to every visitor.",
        "cover": "/static/img/covers/cover-04.svg",
        "published": True,
        "hours_ago": 78,
        "views": 1103,
        "content": """
The first time you accept a blog post from a user, it is tempting to treat Markdown as harmless text. It is not. Markdown permits raw HTML, and HTML can carry scripts, event handlers, tracking pixels and links that execute JavaScript. A publishing platform is a wonderfully efficient way to distribute an attack to every reader.

The contract is simple: every byte of user content passes through a renderer and a sanitizer before it reaches a template.

## Two stages, not one

Python-Markdown turns Markdown into HTML. That HTML is not safe yet. Bleach then parses it and keeps only the tags, attributes and URL schemes on an allowlist.

```python
import bleach
import markdown

ALLOWED_TAGS = set(bleach.sanitizer.ALLOWED_TAGS) | {
    "p", "pre", "code", "span", "div",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "hr", "br", "table", "thead", "tbody", "tr", "th", "td",
}

def _allow_attribute(tag, name, value):
    allowed = {
        "a": {"href", "title", "rel", "target"},
        "img": {"src", "alt", "title"},
        "code": {"class"},
        "span": {"class"},
        "div": {"class"},
    }
    return name in allowed.get(tag, set())

def render_markdown(content):
    converter = markdown.Markdown(
        extensions=["extra", "codehilite", "toc", "sane_lists"]
    )
    html = converter.convert(content or "")
    return bleach.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes=_allow_attribute,
        protocols={"http", "https", "mailto"},
        strip=True,
    )
```

Bleach validates attributes per tag. `class` is fine on a `span` produced by syntax highlighting, but it should never be allowed to smuggle an `onclick` onto a link.

## The threats people forget

- **`javascript:` and `data:` URLs** in links or images. Protocol allowlists handle these.
- **Raw `<script>` blocks** and inline events such as `onerror=`. Strip them at the edge of your trust boundary.
- **Image beacons** that leak every reader's IP address to a third party. This is why many platforms proxy or restrict remote images.
- **Style-based attacks** like full-page overlays in raw HTML. Excluding `style` and all `on*` attributes closes that door.
- **Stored XSS through comments —** text is not Markdown, but it still needs escaping on output. Jinja autoescaping is your friend, as is building DOM nodes with `textContent` in JavaScript.

## Defense in depth

Sanitizing HTML is necessary, not sufficient. I add three more layers:

1. **Content Security Policy.** NEXLOG sends `script-src 'self'`, so an injected inline script would not run even if it slipped through.
2. **Server-side ownership checks.** Only the author can update or delete a post or comment.
3. **Output escaping in templates.** Rendered article HTML is the one place we intentionally mark safe; everything else — titles, usernames, excerpts, comments — is autoescaped.

> Security is not a feature you add before launch. It is the set of defaults that make the unsafe thing harder than the safe thing.

## Test the nasty cases

A sanitizer without tests is a hope. I keep payloads like these in the test suite:

```python
def test_script_tags_are_removed():
    html = render_markdown("Hello <script>alert('xss')</script> world")
    assert "<script" not in html
    assert "onerror" not in render_markdown('<img src="x" onerror="alert(1)">')
    assert "javascript:" not in render_markdown("[click](javascript:alert(1))")
```

If a future extension introduces footnotes, task lists or callouts, the allowlist must expand deliberately. That is the point of a contract: both sides know exactly what is permitted, and everything else is rejected.
""",
    },
    {
        "slug": "from-script-to-service-packaging-python-projects-properly",
        "title": "From Script to Service: Packaging Python Projects Properly",
        "author": "nova",
        "tags": ["Python", "DevOps", "Tooling"],
        "excerpt": "A clean virtual environment, a pinned requirements file, and a tiny app factory will save you from most deployment surprises.",
        "cover": "/static/img/covers/cover-05.svg",
        "published": True,
        "hours_ago": 97,
        "views": 512,
        "content": """
A Python project that runs on your machine is a script. A Python project that runs on someone else's machine next month is a service. The gap between the two is mostly discipline about a few small files.

## Start with an isolated environment

Global installs feel convenient until two projects disagree about the same library. A virtual environment costs one command and removes an entire category of “it worked yesterday” bugs.

```powershell
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

On macOS or Linux the activation line is `source .venv/bin/activate`. Everything after that is identical.

## Pin what you actually tested

There are two useful kinds of dependency files:

- `requirements.txt` lists direct runtime dependencies with exact versions.
- `requirements-dev.txt` starts with `-r requirements.txt` and adds tools like pytest.

```text
Flask==3.1.3
Flask-SQLAlchemy==3.1.1
Flask-Login==0.6.3
Flask-WTF==1.3.0
Markdown==3.11.5
bleach==6.4.0
python-dotenv==1.2.4
```

Exact pins mean a deploy next Friday installs the same code you ran locally. Upgrade deliberately, read the changelogs, run the tests, then bump the numbers in a small commit.

## An app factory keeps configuration honest

Creating the Flask app inside a function makes testing and deployment much easier. Tests can pass a temporary SQLite file and disable CSRF; production can read secrets from the environment.

```python
def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-me"),
        SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", "sqlite:///instance/nexlog.db"),
        MAX_CONTENT_LENGTH=1_000_000,
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    app.register_blueprint(pages_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp)
    return app
```

No database connection is opened at import time. No upload folder is created until it is needed. Importing the module is safe for CLI commands, tests and serverless runtimes alike.

## Configuration belongs in the environment

Anything that changes between machines belongs in environment variables, not in the repository. That includes the secret key, the database URL, and debug flags.

| Variable | Why it exists |
| --- | --- |
| `SECRET_KEY` | Signs session cookies and CSRF tokens |
| `DATABASE_URL` | Points at SQLite locally or Postgres in production |
| `FLASK_DEBUG` | Enables the local reloader, never in production |

Commit a `.env.example` with empty placeholders so the next developer knows what to provide. Never commit the real `.env`.

## Ship with a README that works

The final feature of any project is a README someone can follow on a clean machine. Copy the commands from it, paste them into a fresh terminal, and see if the app starts. If a step was missing, that is a bug — fix the README, not your memory.

Packaging is not bureaucracy around the “real” code. It is the part that makes the real code usable by other people.
""",
    },
    {
        "slug": "sessions-cookies-and-the-art-of-staying-logged-in",
        "title": "Sessions, Cookies, and the Art of Staying Logged In",
        "author": "kai",
        "tags": ["Security", "Web", "Auth"],
        "excerpt": "Logging in is easy. Staying logged in safely — across tabs, restarts and attackers — is where the details live.",
        "cover": "/static/img/covers/cover-06.svg",
        "published": True,
        "hours_ago": 125,
        "views": 835,
        "content": """
When a user clicks “Log in,” a lot happens behind a very small redirect. The server checks a password hash, writes a signed cookie, and trusts the browser to send it back on every request. Most of the security of a web session lives in the flags attached to that cookie, not in the login form.

## Passwords are never stored, only verified

The database should contain a slow, salted hash. Werkzeug's helpers generate one with scrypt by default, which is intentionally expensive to brute-force.

```python
from werkzeug.security import generate_password_hash, check_password_hash

class User(UserMixin, db.Model):
    # ...
    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)
```

The plain password exists only for the duration of that request. Never log it, never email it, and never include the hash in an API response.

## The cookie flags that do the quiet work

| Attribute | What it prevents |
| --- | --- |
| `HttpOnly` | JavaScript reading the session cookie after an XSS bug |
| `Secure` | The cookie traveling over plain HTTP |
| `SameSite=Lax` | Most cross-site request forgery attempts |
| Short server-side expiry | A stolen cookie working forever |

Flask makes these one-line settings, and in production they should all be on:

```python
app.config.update(
    SESSION_COOKIE_NAME="nexlog_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=True,
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)
```

I keep the “remember me” choice separate from the session itself. Unchecked means the browser forgets on close; checked means a dedicated remember cookie with its own lifetime. Either way, logging out clears both.

## CSRF: the request your browser makes for you

A cookie is attached automatically to any request to your domain. If a malicious page can make the browser submit a form to NEXLOG, the browser will helpfully include the session cookie. The fix is a token the attacker cannot read.

Flask-WTF injects a hidden `csrf_token` input into forms and expects an `X-CSRFToken` header on JSON requests. Because the token is tied to the session, a forged request from another origin has no valid value to send.

```javascript
const csrf = document.querySelector('meta[name="csrf-token"]').content;

await fetch("/api/posts", {
  method: "POST",
  headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
  body: JSON.stringify(post),
});
```

The token lives in a `<meta>` tag, not in a non-HttpOnly cookie. That is what makes it useful: the browser sends the cookie automatically, but only same-origin scripts can read the meta tag.

## Sessions are not a profile

It is tempting to store the user's display name, bio and permissions in the session. Don't. Store an identifier and load the user on each request. Sessions are signed, not encrypted, and stale copies of profile data cause confusing bugs.

> Authentication answers “who is making this request?” Authorization answers “are they allowed to do this?” Keep them as separate checks.

With `HttpOnly`, `Secure`, `SameSite` and a CSRF token in place, ordinary session auth is still one of the safest and most ergonomic choices for a server-rendered web app. Sometimes the boring answer is the robust one.
""",
    },
    {
        "slug": "event-driven-patterns-for-small-teams",
        "title": "Event-Driven Patterns for Small Teams",
        "author": "demo",
        "tags": ["Architecture", "Backend"],
        "excerpt": "A draft note on picking the smallest possible event pattern that still buys your team flexibility.",
        "cover": None,
        "published": False,
        "hours_ago": 20,
        "views": 0,
        "content": """
This post is still a draft — it lives here to demonstrate private drafts in NEXLOG. Only the author can see this page before it is published.

## The smallest useful event

Before reaching for Kafka, describe the event in one sentence: who did what, to which thing, and when. If that sentence fits on a sticky note, an outbox table and a scheduled worker will probably take you further than a streaming platform.

## What to write next

- Compare an in-process observer with a database-backed outbox.
- Show the retry loop that makes delivery reliable.
- Add a short section on idempotency keys.

When this draft is published from the editor, it will appear in the public feed, stats and live activity stream, and readers will be able to comment.
""",
    },
    {
        "slug": "pagination-without-pain-cursor-vs-offset",
        "title": "Pagination Without Pain: Cursor vs Offset",
        "author": "mira",
        "tags": ["Databases", "API Design"],
        "excerpt": "Two ways to split a list into pages, one subtle bug that bites offset pagination, and how to choose without overengineering.",
        "cover": None,
        "published": True,
        "hours_ago": 151,
        "views": 604,
        "content": """
Every list eventually grows past one screen. The first pagination you write is almost always `LIMIT` with an `OFFSET`, and for a blog with a few hundred posts it works perfectly well. Still, it is worth understanding what you are trading away.

## Offset pagination: simple and familiar

```sql
SELECT id, title, created_at
FROM posts
WHERE published = true
ORDER BY created_at DESC, id DESC
LIMIT 6 OFFSET 12;
```

Page numbers are trivial to build, jumping to page 7 is one query, and users understand it. The cost appears as the offset grows: the database still has to walk past every skipped row. On a table with a million rows, page 10,000 is slow.

There is a second, sneakier problem: rows move. If a new post is published while someone is reading page two, every item shifts down by one and the reader can see a duplicate on the next page.

## Cursor pagination: stable and cheap

Instead of asking for “items 13 through 18,” ask for “the next six items older than this one.” The cursor is usually an encoded pair of the sort key and a tie-breaker.

```sql
SELECT id, title, created_at
FROM posts
WHERE published = true
  AND (created_at, id) < (:last_created_at, :last_id)
ORDER BY created_at DESC, id DESC
LIMIT 6;
```

The index on `(created_at, id)` lets the database jump straight to the starting point. New rows inserted at the top never shift the page you are reading, and performance stays flat whether you are on page one or page ten thousand.

The trade-off: you cannot jump directly to page 42, and you need a deterministic sort with a unique tie-breaker. Two posts with identical timestamps would otherwise cause one to be skipped.

| Need | Offset | Cursor |
| --- | --- | --- |
| Jump to an arbitrary page | Yes | No |
| Stable while rows change | No | Yes |
| Constant query cost | No | Yes |
| Simple implementation | Yes | Slightly more code |

## What NEXLOG does

For an editorial blog, numbered pages are a good fit: readers expect them, the dataset is small, and the code stays readable. The API caps `per_page` at 12 and always sorts by `(created_at, id)` so results are deterministic.

If this feed grew into an infinite-scroll timeline with heavy traffic, I would switch the “next page” endpoint to a cursor and keep the numbered pages only for archive views.

> Choose the simplest pagination your product's reading pattern needs. Then write down the condition that would make you change it.

There is no single right answer here — only a trade-off worth making on purpose.
""",
    },
    {
        "slug": "five-tiny-css-tricks-that-make-dashboards-feel-fast",
        "title": "Five Tiny CSS Tricks That Make Dashboards Feel Fast",
        "author": "demo",
        "tags": ["CSS", "Frontend", "UX"],
        "excerpt": "Perceived performance is a design material. These small details make interfaces feel responsive before JavaScript even runs.",
        "cover": None,
        "published": True,
        "hours_ago": 194,
        "views": 421,
        "content": """
“Fast” is rarely a single benchmark. It is a feeling built from dozens of small signals: a button that reacts under your finger, a panel that arrives from the right direction, a layout that never jumps. Here are five CSS details I reach for constantly.

## 1. Reserve space before images arrive

Layout shift feels like a bug even when everything loaded in under a second. Give covers and avatars a fixed aspect ratio so the rest of the page never has to move.

```css
.post-cover {
  aspect-ratio: 16 / 9;
  overflow: hidden;
  border-radius: 16px;
}
.post-cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
```

## 2. Transition transform and opacity — almost nothing else

Animating `width`, `top` or `box-shadow` makes the browser recalculate layout or repaint large areas every frame. `transform` and `opacity` can run on the compositor.

```css
.card {
  transition: transform 220ms ease, border-color 220ms ease;
}
.card:hover {
  transform: translateY(-4px);
  border-color: rgba(56, 232, 255, 0.45);
}
```

The subtle lift reads as responsiveness without moving the content around it.

## 3. Use a skeleton instead of a spinner

A spinner says “wait.” A skeleton says “here is where the content will be.” When the comment list loads, showing three soft placeholder rows makes the same half-second feel shorter and prevents the page height from jumping when real comments appear.

```css
.skeleton {
  background: linear-gradient(90deg, #101828 25%, #1a2540 37%, #101828 63%);
  background-size: 400% 100%;
  animation: shimmer 1.4s ease infinite;
}
@keyframes shimmer {
  from { background-position: 100% 0; }
  to { background-position: 0 0; }
}
```

## 4. Add a hit of instant feedback on buttons

Hover transitions are lovely; press feedback is what your thumb notices. A one-pixel downward nudge on `:active` makes a button feel physical.

```css
.btn:active {
  transform: translateY(1px) scale(0.99);
}
```

## 5. Respect reduced motion, loudly enough to matter

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.001ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.001ms !important;
    scroll-behavior: auto !important;
  }
}
```

This is not only polite. For people with vestibular disorders, motion can cause real nausea. Handing them a calm interface is part of performance too.

## The common thread

Every trick above reduces uncertainty. Space is reserved, so nothing jumps. Feedback is immediate, so the interface feels attentive. Motion is meaningful, so it never becomes noise. None of it requires a framework, and all of it compounds across a product.
""",
    },
]

SEED_COMMENTS = [
    {
        "post": "designing-a-rest-api-youll-hate-less-in-six-months",
        "author": "kai",
        "hours_ago": 2.2,
        "body": "The “PATCH changes only what was sent” distinction is the one that always trips people up. Saving this for our next API review.",
    },
    {
        "post": "designing-a-rest-api-youll-hate-less-in-six-months",
        "author": "mira",
        "hours_ago": 1.4,
        "body": "As the frontend person on the other side of these contracts: thank you for the consistent error envelope. Field-level errors save so much guessing.",
    },
    {
        "post": "designing-a-rest-api-youll-hate-less-in-six-months",
        "author": "demo",
        "hours_ago": 0.5,
        "body": "Testing this right now on NEXLOG — the 403 vs 404 distinction is such a small detail with a big effect on privacy.",
    },
    {
        "post": "the-quiet-power-of-sqlite-in-2026",
        "author": "dev",
        "hours_ago": 20,
        "body": "WAL mode plus a busy timeout is the underrated combo. Also worth mentioning backups: `sqlite3 blog.db \".backup 'backup.db'\"` is wonderfully boring.",
    },
    {
        "post": "the-quiet-power-of-sqlite-in-2026",
        "author": "demo",
        "hours_ago": 9,
        "body": "I moved a small side project back to SQLite last month and cut my hosting bill in half. The file really is enough more often than people admit.",
    },
    {
        "post": "making-a-background-feel-alive-without-burning-the-gpu",
        "author": "sana",
        "hours_ago": 44,
        "body": "“If a reader notices the background more than the article, it has failed” — printing that above my desk. The reduced-motion fallback is exactly right.",
    },
    {
        "post": "making-a-background-feel-alive-without-burning-the-gpu",
        "author": "nova",
        "hours_ago": 27,
        "body": "The pulse travelling along a connection is such a nice metaphor for an idea moving between people. It also runs smoothly on my old laptop, which is a win.",
    },
    {
        "post": "making-a-background-feel-alive-without-burning-the-gpu",
        "author": "kai",
        "hours_ago": 15,
        "body": "Pausing on `document.hidden` is a detail most canvas demos forget. Battery life appreciates it.",
    },
    {
        "post": "markdown-is-a-contract-rendering-user-content-safely",
        "author": "mira",
        "hours_ago": 70,
        "body": "The reminder that comments are plain text but still need output escaping is important. `textContent` all the way in the DOM renderer.",
    },
    {
        "post": "markdown-is-a-contract-rendering-user-content-safely",
        "author": "sana",
        "hours_ago": 48,
        "body": "Would love a follow-up on image uploads and whether you would proxy remote images. The tracking-pixel point is one people rarely think about.",
    },
    {
        "post": "from-script-to-service-packaging-python-projects-properly",
        "author": "demo",
        "hours_ago": 80,
        "body": "The “copy the README into a clean terminal” test caught three missing steps when I set up my last project. Highly recommend.",
    },
    {
        "post": "sessions-cookies-and-the-art-of-staying-logged-in",
        "author": "dev",
        "hours_ago": 110,
        "body": "One more layer: rotate the session identifier on login. It is a tiny change that closes session fixation. Otherwise this is a great checklist.",
    },
    {
        "post": "sessions-cookies-and-the-art-of-staying-logged-in",
        "author": "mira",
        "hours_ago": 96,
        "body": "I had never connected the meta-tag CSRF token back to HttpOnly so clearly. Same-origin scripts only — that is the whole trick.",
    },
    {
        "post": "pagination-without-pain-cursor-vs-offset",
        "author": "nova",
        "hours_ago": 132,
        "body": "The tie-breaker point is key. `(created_at, id)` in both the ORDER BY and the cursor condition, or you will eventually skip a row at a page boundary.",
    },
    {
        "post": "pagination-without-pain-cursor-vs-offset",
        "author": "sana",
        "hours_ago": 120,
        "body": "Appreciate the “choose the simplest thing your reading pattern needs” framing. Numbered pages are still fine for an archive.",
    },
    {
        "post": "five-tiny-css-tricks-that-make-dashboards-feel-fast",
        "author": "mira",
        "hours_ago": 168,
        "body": "Aspect-ratio boxes and the one-pixel active nudge are in every project I touch now. Small things, very noticeable.",
    },
]


def seed_database() -> None:
    """Insert demo users, posts, tags and comments into an empty database."""

    now = utcnow()

    users: dict[str, User] = {}
    for spec in SEED_USERS:
        user = User(
            username=spec["username"],
            display_name=spec["display_name"],
            email=spec["email"],
            bio=spec["bio"],
            created_at=now - timedelta(days=spec["days_ago"]),
        )
        user.set_password(SEED_PASSWORD)
        db.session.add(user)
        users[spec["username"]] = user
    db.session.flush()

    posts: dict[str, Post] = {}
    for spec in SEED_POSTS:
        created_at = now - timedelta(hours=spec["hours_ago"])
        post = Post(
            title=spec["title"],
            slug=spec["slug"],
            excerpt=spec["excerpt"],
            content=spec["content"].strip(),
            cover_image=spec["cover"],
            published=spec["published"],
            views=spec["views"],
            author=users[spec["author"]],
            created_at=created_at,
            updated_at=created_at,
        )
        db.session.add(post)
        post.tags = resolve_tags(
            [(tag, slugify(tag, max_length=40, fallback="tag")) for tag in spec["tags"]]
        )
        posts[spec["slug"]] = post
    db.session.flush()

    for spec in SEED_COMMENTS:
        created_at = now - timedelta(hours=spec["hours_ago"])
        db.session.add(
            Comment(
                body=spec["body"],
                post=posts[spec["post"]],
                author=users[spec["author"]],
                created_at=created_at,
                updated_at=created_at,
                edited=False,
            )
        )

    db.session.commit()


def seed_if_empty() -> bool:
    """Seed only when there are no users. Returns True if data was inserted."""

    if db.session.query(User.id).first() is not None:
        return False

    try:
        seed_database()
    except IntegrityError:
        # Another cold-start instance won the race; the data exists now.
        db.session.rollback()
        return False
    return True

# START HERE — the beginner's guide

This file assumes you have **never used Git or Docker**. Read it top to bottom.
Nothing here needs a paid account.

Everything below is already written in this repo:

| Piece | File | What it is |
|---|---|---|
| The app | `main.py`, `ai_extract.py`, `voice_nlu.py`, `static/index.html` | FastAPI + a single HTML page |
| Python deps | `requirements.txt` | what `pip` installs |
| Docker build | `Dockerfile` | recipe for a container that runs the app |
| One-command start | `docker-compose.yml` | `docker compose up --build` → app on port 8000 |
| Live URL | `render.yaml` | tells Render how to host the same Dockerfile |
| Auto-built image | `.github/workflows/docker.yml` | GitHub builds the image for you on every push |
| Key template | `.env.example` | names of the optional keys, no values |

---

## 0. Short answer: are the Gemini and WhatsApp keys included?

**No — and they must not be.** API keys are like passwords: they are never
written into a Git repo. Anyone could read the repo, spend your quota, or post
the bill to WhatsApp on your account.

What *is* included is the **code that uses them**, plus the exact variable names.
You add the values in one of two places:

| Where you run the app | Where you put the keys |
|---|---|
| Your own laptop (Docker or `uvicorn`) | a file called `.env` in this folder |
| Render (the public URL) | Render dashboard → your service → **Environment** |

Both places read the **same names**:

```
GEMINI_API_KEY        # Google Gemini (AI extraction)
WHATSAPP_TOKEN        # Meta WhatsApp Cloud API token
WHATSAPP_PHONE_ID     # Meta "Phone number ID"
WHATSAPP_WABA_ID      # optional
```

The app is built to work **without** them:

- No `GEMINI_API_KEY` → the header says "local engine" and a built-in
  English/Hinglish rule-based parser still turns speech into bill rows. The
  WhatsApp button then just downloads the PDF instead of sending it.
- With `GEMINI_API_KEY` → free-form sentences ("रमेश को ढाई सौ का माल, पचास
  उधार") get parsed much more accurately by Gemini.

So: **the hackathon demo runs with zero keys.** Keys are an upgrade, not a
requirement. Part 5 and Part 6 below show exactly how to add each one.

---

## 1. What you need installed

Check what you already have. Open **Git Bash** (right-click on your desktop or
Start menu → "Git Bash Here") and run:

```bash
git --version
python --version
docker --version
```

- `git` prints a version → you already have Git. Skip to Part 2.
- `python` prints 3.10+ → good, you can run the app without Docker.
- `docker` says "command not found" → that is fine for now; Part 3 installs it.

You also need accounts (both free):

1. **GitHub** — <https://github.com/signup>
2. **Render** — <https://dashboard.render.com/register> (sign in *with GitHub*,
   it is one click and saves you a password)

---

## 2. Git and GitHub, explained in one paragraph each

**Git** is a time machine for a folder. You take a *snapshot* (`commit`) of the
folder whenever you finish something, so you can always go back. **GitHub** is a
website that stores a copy of that folder online, so other people (and Render)
can download it. A **remote** is the nickname Git uses for that online copy —
everyone calls it `origin`. A **branch** is a line of snapshots; we use one
called `main`. **Push** means "upload my snapshots to the remote".

### 2.1 Tell Git who you are (once per computer)

```bash
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
```

Use the same email as your GitHub account. This only labels your commits.

### 2.2 Check the repo is clean

```bash
cd ~/.config/freebuff-desktop/local-projects/ca0f7540-a4d7-41c1-b517-df138256a87b/kaam-parchi
git status
```

(Tip: in Git Bash you can type `cd kaam` and press **Tab** to auto-complete.)

Expected: `nothing to commit, working tree clean`, on branch `main`. There are
already two commits in this repo.

> Do **not** run `git init` again and do **not** run `git add ..` from a parent
> folder. This repo is deliberately its own folder so it never picks up the
> unrelated files that live above it.

### 2.3 Create the empty repo on GitHub

1. Go to <https://github.com/new>.
2. **Repository name:** `kaam-parchi`
3. **Public** (required by the hackathon rules).
4. **Do NOT** tick "Add a README", "Add .gitignore" or "Choose a license".
   Those create a commit on GitHub that your local folder does not have, and
   your first push will then be rejected with a confusing error.
5. Click **Create repository**. You will land on a page full of commands —
   ignore them, we use the ones below.

### 2.4 Connect the folder to GitHub and push

Replace `YOURNAME` with your GitHub username:

```bash
git remote add origin https://github.com/YOURNAME/kaam-parchi.git
git branch -M main
git push -u origin main
```

What each line does:

- `git remote add origin ...` — saves the GitHub address under the name `origin`.
- `git branch -M main` — makes sure the branch is called `main` (GitHub's default).
- `git push -u origin main` — uploads, and `-u` remembers the pairing so later
  you only type `git push`.

**Authentication:** a small GitHub window pops up the first time and asks you to
sign in through the browser. Click **Sign in with your browser** → **Authorize**.
Git Credential Manager stores it, so you only do this once.

If no window appears (or it fails), use a token instead: GitHub → your avatar →
**Settings** → **Developer settings** → **Personal access tokens** →
**Tokens (classic)** → **Generate new token (classic)** → tick **`repo`** →
generate → copy the `ghp_...` string and paste it as the **password** when Git
asks. Treat that string like a password; do not paste it into a chat.

### 2.5 Verify on GitHub

Refresh `https://github.com/YOURNAME/kaam-parchi`. You should see `main.py`,
`Dockerfile`, `docker-compose.yml`, `render.yaml`, `README.md`, and a green
"Actions" run called **docker**. **`.env` must not appear anywhere** — that file
holds your keys and is ignored by `.gitignore`.

Later, after any change, the cycle is always these three commands:

```bash
git status                 # what changed
git add -A                 # stage everything you want in the snapshot
git commit -m "what I changed"
git push
```

---

## 3. Docker: what those two files actually do

A **Dockerfile** is a recipe: "start from Python 3.12, install
`requirements.txt`, copy the code in, run this command". Building it produces an
**image**; running the image produces a **container** — a tiny self-contained
computer with Python and the app inside, so nothing depends on what is installed
on your laptop.

`docker-compose.yml` is a one-page wrapper around that recipe. It says *which*
container to build, *which port* to expose, and *which* environment variables to
pass through:

```yaml
ports:
  - "8000:8000"      # HOST:CONTAINER — laptop port 8000 → app port 8000
```

The hackathon says "app exposed on a port in docker-compose.yml" — that is this
line. The app itself reads `$PORT` and falls back to `8000`, which is why the
same image also works on Render, which hands it `10000`.

### 3.1 Install Docker Desktop (Windows)

1. Download: <https://www.docker.com/products/docker-desktop/>
2. Run the installer, keep "Use WSL 2" ticked, reboot when it asks.
3. Open **Docker Desktop** and wait until the bottom-left corner says
   **Engine running** (a whale icon, not "starting").
4. Back in Git Bash: `docker --version` and `docker compose version` should both
   print versions.

Docker Desktop must be **open and running** every time you use Docker. If it is
closed you get `error during connect` or `cannot connect to the Docker daemon`.

### 3.2 Start the app with one command

```bash
cd ~/.config/freebuff-desktop/local-projects/ca0f7540-a4d7-41c1-b517-df138256a87b/kaam-parchi
docker compose up --build
```

- `--build` rebuilds the image (use it the first time and after code changes).
- The first run downloads Python and installs packages: 2–4 minutes. Later runs
  are seconds.
- Wait for a line containing `Uvicorn running on http://0.0.0.0:8000`.

Open <http://localhost:8000> in your browser. The header will say the AI is off
(no key) — **that is the expected keyless state**, not a bug.

### 3.3 Adding keys for local Docker

```bash
cp .env.example .env
notepad .env          # fill GEMINI_API_KEY=... etc, save, close
docker compose up --build
```

Compose reads `.env` on its own and passes the values in (see the
`${VAR:-}` lines). `.env` is in `.gitignore`, so `git status` stays clean.

**Never** put a key in `docker-compose.yml`, `render.yaml`, or the source — those
are committed.

### 3.4 Everyday Docker commands

```bash
docker compose logs -f          # live logs, Ctrl+C to stop watching
docker compose ps               # is the container up? (healthcheck status)
docker compose down             # stop and remove the container
docker compose up --build -d    # run in the background
docker compose down -v          # stop and delete everything, clean slate
```

### 3.5 Common errors

| Message | Fix |
|---|---|
| `docker: command not found` | Docker Desktop not installed or not in PATH; reinstall / reopen the terminal |
| `error during connect` / `cannot connect to the Docker daemon` | Docker Desktop is closed — open it, wait for "Engine running" |
| `port is already allocated` / `bind: address already in use` | something else uses 8000. Change the left side: `- "8080:8000"`, then open <http://localhost:8080> |
| `WSL 2 installation is incomplete` | run `wsl --install` in PowerShell **as administrator**, reboot |
| Build fails on `pip install` | you are online? `docker compose build --no-cache` once |

---

## 4. A live public URL with Render (optional, ~5 minutes)

Why Render: it builds **this same Dockerfile** on its servers, so you never
install a server or manage HTTPS. The blueprint `render.yaml` already describes
the service, so this is mostly clicking **Apply**.

1. Go to <https://dashboard.render.com> → **New** → **Blueprint**.
2. Connect your GitHub account if asked, then pick the `kaam-parchi` repo.
3. Render shows the service from `render.yaml`: name `kaam-parchi`, runtime
   Docker, plan **Free**. It also lists the seven key names and asks for values.
   **Leave them empty** and continue — the app runs without them.
4. Click **Apply** / **Create**. The first build takes ~3–6 minutes; watch
   **Logs** and wait for `Uvicorn running`.
5. Open the URL shown at the top, like
   `https://kaam-parchi-abc1.onrender.com`.

Checks on the live site:

- The page loads with the "Kaam Parchi" header.
- `https://...onrender.com/api/status` returns
  `{"ai": false, "model": "local engine", "whatsapp": false, ...}` — correct
  without keys.
- Type a sentence and press the parse button → rows appear.
- Click **Print** → a bill comes out. (The **microphone** needs HTTPS *and* a
  supported browser: Chrome or Edge. The Render URL is HTTPS, so the mic works
  there; `localhost` is also treated as secure.)

Things a free instance does:

- **Sleeps after 15 idle minutes.** The next visit takes 30–60 s to wake. Open
  the link once right before you present or submit.
- **Has no permanent disk.** `bill_no` numbering restarts at `KP-...-001` after
  every deploy or restart. That is harmless for a demo; say so if asked.
- **Redeploys on every push** to `main` (`autoDeploy: true`), so the public site
  follows the repo automatically.

---

## 5. Adding the Gemini key (optional, 2 minutes, free)

Gemini does the "understand messy speech" part; without it the app falls back to
the local parser.

1. Go to <https://aistudio.google.com/apikey> and sign in with a Google account.
2. **Create API key** → copy the string (looks like `AIza...`).
3. Add it as **`GEMINI_API_KEY`**:
   - Local/Docker: `GEMINI_API_KEY=AIza...` in `.env`, then restart.
   - Render: service → **Environment** → **Add Environment Variable** →
     key `GEMINI_API_KEY`, value the string → **Save**. Render redeploys itself
     in a minute or two.
4. Verify: open `/api/status`. `"ai"` becomes `true` and `"model"` shows a
   Gemini model, e.g. `gemini-3-flash-preview`. The header pill stops saying
   "key not set".

Notes:

- Only `GEMINI_API_KEY` is needed; do **not** also set `OPENAI_BASE_URL` for
  Gemini — the code switches to Gemini's endpoint automatically when only a
  Gemini key is present.
- The free tier has per-minute and per-day limits. If you hit them, the app
  reports the upstream error; the local parser still gets you a bill.
- Rotate (delete and recreate) the key after the hackathon, especially if it was
  ever pasted into a chat or screenshot.

---

## 6. Adding WhatsApp sending (optional, the fiddly one)

Without WhatsApp credentials, **nothing is broken**: the send button downloads
the PDF so you can forward it yourself. Real WhatsApp delivery needs a Meta
developer app, and it is the part with the most paperwork. Only do this if you
actually want the PDF to arrive on a customer's phone during the demo.

### 6.1 What Meta gives you

1. Go to <https://developers.facebook.com/apps> → **Create app** → type
   **Business** → give it a name.
2. In the app, **Add product → WhatsApp → Set up**. Meta creates a **test
   WhatsApp number** for you and a WhatsApp Business Account (WABA).
3. Open **WhatsApp → API Setup**. On that page you will find:
   - **Temporary access token** (valid ~24 hours) — fine for a demo.
   - **Phone number ID** — a 15–16 digit number. This is **not** the phone
     number. Copy it.
   - **WhatsApp Business Account ID** — optional; the app can use it to look up
     the phone id if you leave `WHATSAPP_PHONE_ID` blank.
4. Under **To**, add the phone number(s) that may receive messages (up to 5 in
   test mode), including your own. A number that is not on that list gets
   `(#131030) Recipient phone number not in allowed list`.
5. Send the "hello_world" test message Meta offers, just to prove the number
   works.

### 6.2 The three variables

```
WHATSAPP_TOKEN=EAAG...        # temporary token from API Setup
WHATSAPP_PHONE_ID=123456789012345
WHATSAPP_WABA_ID=              # optional, can stay empty
```

Add them to `.env` (local) or Render **Environment** (live), exactly like the
Gemini key. Never commit them; the temporary token expires, and a leaked
permanent token can send messages on your account.

For something longer-lived than 24 hours, create a **System User** in Meta
Business Settings, give it the `whatsapp_business_messaging` permission, and
generate a **permanent token** for it. That is the "system-user token" the
README mentions.

### 6.3 Honest limits you should know before demoing

- **24-hour window.** WhatsApp only lets a business send a *free-form* message
  (like this PDF) to someone who messaged you in the last 24 hours. A cold
  customer number needs a **pre-approved template message** instead. For a demo,
  have the "customer" phone send "hi" to the test number first, then send the
  bill — that opens the window.
- **Test mode** only messages the numbers you added in step 6.1.4.
- **Production** needs business verification, a real phone number, and per-
  conversation pricing. Not necessary for the hackathon.
- **`/api/status`** shows `"whatsapp": true` once a token and phone id are
  present — that is your "credentials look right" check.

The code path, for reference: `POST /api/whatsapp` renders the PDF with
reportlab, uploads it to `/{phone_id}/media`, then posts a `document` message to
`/{phone_id}/messages`. Meta's errors are passed through in readable form, so a
failure tells you which of the above is wrong.

---

## 7. Submission checklist

- [ ] `git push` done; repo is **public**; `main.py`, `Dockerfile`,
      `docker-compose.yml`, `.env.example` all visible on GitHub.
- [ ] `.env` is **not** on GitHub (search the repo for `AIza` / `EAAG` → no hits).
- [ ] `docker-compose.yml` exposes a port (`8000:8000`) and
      `docker compose up --build` starts the app.
- [ ] App opens with **no keys** and shows the main screen.
- [ ] `.env.example` exists with empty placeholders.
- [ ] Code is well over 300 lines of your own work (this repo is ~4,000).
- [ ] Optional: Render URL loads, `/api/status` answers, mic works over HTTPS.
- [ ] Open the Render URL ~2 minutes before presenting so it is awake.
- [ ] Rotate any key/token that was ever shared in a chat or screenshot.

---

## 8. Glossary

| Word | Meaning |
|---|---|
| repo / repository | the project folder Git is tracking |
| commit | a saved snapshot with a message |
| remote / `origin` | the GitHub copy of the repo |
| branch / `main` | a line of commits; `main` is the default one |
| push / pull | upload / download commits |
| clone | download a repo for the first time (`git clone <url>`) |
| image | a built Docker recipe (read-only) |
| container | a running image, i.e. the app inside its own mini-computer |
| compose | the tool that builds and runs the container from `docker-compose.yml` |
| env var | a named setting passed to the app at runtime, e.g. `GEMINI_API_KEY` |
| `.env` | a local file of env vars; ignored by Git, never uploaded |
| blueprint | Render's name for reading `render.yaml` and creating the service |

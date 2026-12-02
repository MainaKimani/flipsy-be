# Flipsy backend

Django + DRF API for Flipsy, used by the Angular portal and the Flutter app.
Product and technical design live one folder up:
`../Reading Accountability App — PRD.md` and `../Reading Accountability App — TRD.md`.

## Layout

```
config/            settings (base, local, prod, test), urls, asgi/wsgi, celery
apps/
  common/          BaseModel (UUID pk + timestamps), error shape, request log, health
  accounts/        User, emailed-code + Google sign-in, devices and JWT
  notifications/   transactional email (templates/emails/<name>/), Celery send task
requirements/      base.txt (runtime), dev.txt (+ tests)
```

New feature apps (library, reading, social, sharing, tracks, chat) go under
`apps/` as the build plan reaches them. Business rules go in each app's
`services.py` (or a focused module like `accounts/otp.py`), not in views.

## Run it

Python 3.12 and PostgreSQL 16. Redis is optional locally: without
`REDIS_URL`, the cache is in memory and Celery tasks run inline.

```sh
uv venv .venv --python 3.12 && uv pip install -r requirements/dev.txt   # or python -m venv + pip
cp .env.example .env              # set SECRET_KEY; DATABASE_URL defaults to postgres:///flipsy
createdb flipsy
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser   # admin at /admin/, the only password sign-in
.venv/bin/python manage.py runserver
```

Or everything in containers: `docker compose up --build`, then
`docker compose exec api python manage.py migrate`.

- API docs (Swagger): http://localhost:8000/api/v1/docs
- OpenAPI schema (used to generate the portal and app clients): `/api/v1/schema`,
  or `python manage.py spectacular --file schema.yml`
- Tests: `.venv/bin/pytest` (needs a Postgres role that can create databases)

With no `EMAIL_PROVIDER`, emails (including sign-in codes) print to the
server console.

## API so far

Base path `/api/v1/`. JSON. Authenticated endpoints take
`Authorization: Bearer <access>`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | — | 200 while the database answers (uptime check) |
| POST | `/auth/otp/request` | — | `{email}` → 202. Emails a 6-digit code. Same answer whether or not the account exists |
| POST | `/auth/otp/verify` | — | `{email, code, device_name?}` → `{user, tokens, created}`. Creates the account on first sign-in (201) |
| POST | `/auth/google` | — | `{id_token, device_name?}` → same as above. Verified Google emails only |
| POST | `/auth/refresh` | — | `{refresh}` → new `{access, refresh}`; the old refresh token stops working |
| POST | `/auth/logout` | JWT | Signs this device out; all its tokens stop working |
| GET, PATCH | `/me` | JWT | Profile: username, display_name, phone, yearly_goal, timezone, avatar_url |
| DELETE | `/me` | JWT | `{email}` (typed to confirm) → 204. Erases details and avatar, signs every device out, frees the email |
| GET | `/me/export` | JWT | Everything stored about the user, as JSON |
| POST, DELETE | `/me/avatar` | JWT | Upload (multipart `image`, max 5 MB; stored as a 512 px JPEG) or remove the profile picture |
| GET | `/users/{id}/avatar` | JWT | A user's profile picture (the `avatar_url` in profiles) |
| POST, DELETE | `/me/devices` | JWT | `{push_token}`: register or remove this device's FCM token |

Apps send `X-App-Platform: android|ios` and `X-App-Version`; anything else is
treated as the web portal.

### Errors

Every error has one shape; clients branch on `code`:

```json
{"error": {"code": "otp_wrong_code", "message": "That code isn't right. 3 tries left.", "fields": {}, "attempts_left": 3}}
```

Validation errors use `code: "invalid"` with per-field messages in `fields`.
429s carry `retry_after` (seconds). A revoked or idle device gets 401
`session_revoked`: drop the tokens and show sign-in.

### Sign-in rules

- Codes: 6 digits, stored only as an HMAC, valid 5 minutes, 5 wrong tries, a
  new code cancels the previous one, 3 codes per address per 10 minutes.
  Sign-in endpoints are also throttled per IP (`THROTTLE_AUTH`).
- Tokens: access 15 minutes, refresh 30 days, rotated on every refresh with
  the old one blacklisted.
- Each sign-in creates a `Device`; tokens carry its id (`sid`) and are
  accepted only while it is signed in and used within `DEVICE_IDLE_DAYS`.

## Kept simple for now

These work end to end but will grow with later build phases:

- **Export** returns JSON directly; it becomes an emailed file once books,
  sessions and messages make it large.
- **Account deletion** clears what exists today. Each new app that stores
  personal data adds its clean-up to `accounts.services.erase_account`.
- **Avatars** are served by Django after a sign-in check; signed URLs and
  Nginx X-Accel serving come with the files app.
- **Push tokens** are stored per device; sending arrives with notifications.

## Email

Each email is a folder in `apps/notifications/templates/emails/<name>/` with
`subject.txt`, `body.txt` and `body.html` (extending `emails/base.html`).
Send one with `apps.notifications.email.send_email("<name>", to, context)`:
it is queued to Celery after the transaction commits and retried up to 3
times with backoff. Pass `valid_for=` for emails that go stale (codes).

`DEFAULT_FROM_EMAIL` and `SUPPORT_EMAIL` default to placeholder
`flipsy.app` addresses locally; production settings have no defaults and
refuse to start without them.

To send for real, set `EMAIL_PROVIDER` (an Anymail backend such as `brevo`
or `resend`) and `EMAIL_API_KEY`, and set SPF, DKIM and DMARC on the sending
domain.

# Google OAuth + Drive setup

Each user connects **their own** Google account. Uploads always land in the
uploader's own `ScreenshotLibrary` folder — there is no cross-account
fallback, ever. Neon PostgreSQL stores all metadata, connections, gallery
membership, upload records, quota snapshots and sync state; Google Drive
stores the image bytes. Tokens are Fernet-encrypted at rest in Neon and are
never returned by any API.

## 1. Google Cloud Console

1. Create/select a project at <https://console.cloud.google.com>.
2. **APIs & Services → Library**: enable the **Google Drive API**.
3. **APIs & Services → OAuth consent screen**:
   - App type: External. App name, support email, developer email.
   - Scopes: add only these four —
     `openid`,
     `https://www.googleapis.com/auth/userinfo.email`,
     `https://www.googleapis.com/auth/userinfo.profile`,
     `https://www.googleapis.com/auth/drive.file`
     (never the broad `drive` / `drive.readonly` scopes).
   - **Test users**: add both users' Google accounts while in Testing mode.
4. **APIs & Services → Credentials → Create OAuth client ID → Web application**:
   - Authorized redirect URIs: your callback, exactly as configured, e.g.
     `http://localhost:8000/api/auth/google/callback/` locally
     (use the public API origin in production; a client can hold several URIs,
     so keep the production one too). The local URI must use the same loopback
     hostname you open the app on — `localhost`, not `127.0.0.1`, when the SPA
     runs at `http://localhost:3000`.
5. Copy the client ID + secret into `.env` (see `backend/.env.example`).

## 2. Testing mode vs Production (read this)

While the consent screen is in **Testing** mode, Google expires refresh
tokens that carry Drive scopes **7 days** after they were issued. When that
happens the API returns `401 GOOGLE_REAUTH_REQUIRED` and the affected user
just reconnects — nothing is lost, files stay in Drive.

To remove the 7-day expiry: **Publish** the consent screen (OAuth consent
screen → Publish app) and complete Google's verification for the Drive
scope. For a private two-person app this is a one-time manual step in the
Cloud Console; set `GOOGLE_OAUTH_ENVIRONMENT=production` in `.env` after.

## 3. Environment

Copy `backend/.env.example` values into the repo-root `.env` (compose reads
it; local `manage.py` also loads it as a fallback):

| Variable | Purpose |
| --- | --- |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | OAuth client from step 1.4 |
| `GOOGLE_REDIRECT_URI` | Must match the Console redirect URI exactly; locally `http://localhost:8000/api/auth/google/callback/` (same loopback hostname as `FRONTEND_URL`) |
| `GOOGLE_TOKEN_ENCRYPTION_KEY` | Fernet key; comma-separate several to rotate. Generate: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `GOOGLE_OAUTH_SCOPES` | Defaults to the four scopes above |
| `GOOGLE_OAUTH_ENVIRONMENT` | `testing` or `production` (documentation marker) |
| `MAX_UPLOAD_SIZE_MB` | Upload ceiling (default 50) |
| `CORS_ALLOW_CREDENTIALS` | `true` when the Nuxt frontend must carry the session cookie for OAuth |
| `FRONTEND_URL` | Where the OAuth callback redirects the browser after consent (default `http://localhost:3000`; keep its loopback hostname aligned with `GOOGLE_REDIRECT_URI`) |
| `DATABASE_URL` | Neon connection string (existing) |

### Local dev loopback hosts

Browsers treat `localhost` and `127.0.0.1` as different sites, so the session
cookie and the signed `aa_google_oauth_nonce` cookie set at login are only sent
back to the same hostname. Pick one hostname and use it everywhere:

- open the app at `http://localhost:3000`;
- set `GOOGLE_REDIRECT_URI=http://localhost:8000/api/auth/google/callback/`
  and `FRONTEND_URL=http://localhost:3000`;
- register that exact redirect URI in the Google Cloud OAuth client.

Mixing spellings makes the callback miss the nonce cookie and fail with
`INVALID_OAUTH_STATE`. The login endpoint now rejects the mismatch up front
with `400 GOOGLE_LOOPBACK_HOST_MISMATCH` (naming the corrected value), and
Django's system check warns `gdrive.W001` when `GOOGLE_REDIRECT_URI` and
`FRONTEND_URL` disagree. Also unset or override `NUXT_PUBLIC_API_BASE` for
local dev if it is still exported for a deploy (e.g.
`https://animearchive-api.wasmer.app/api`), otherwise the local SPA talks to
and completes OAuth against production.

Restart the API after changing env (`docker compose up -d api` or rebuild).

## 4. Connecting two independent accounts

1. Sign in to the app as user 1 (Django session/admin-created user).
2. `GET /api/auth/google/login/` → open the returned `authorization_url`,
   sign in with Google account 1, consent. The callback creates user 1's
   `ScreenshotLibrary` folder and encrypted connection row.
3. Repeat as user 2 with Google account 2. Each callback is bound to the
   signed-in app user via server-side OAuth state — one user's callback can
   never overwrite the other's connection, and the same Google account
   cannot be claimed by two app users.
4. `GET /api/auth/google/status/` shows each user's own connection state
   (no tokens are ever exposed).

## 5. Endpoints

| Endpoint | Description |
| --- | --- |
| `GET /api/auth/google/login/` | Authorization URL for the signed-in user (offline access + consent, PKCE, state) |
| `GET /api/auth/google/callback/?code&state` | Exchange code, store encrypted tokens, ensure `ScreenshotLibrary` folder. Browser navigations are redirected back to `<FRONTEND_URL>/settings?google=connected` (or `?google=error&message=…` on failure); non-HTML clients get the JSON summary |
| `GET /api/auth/google/status/` | Own connection status (`connected`, `reauth_required`, `has_refresh_token`, …) |
| `POST /api/auth/google/disconnect/` | Revoke + clear own tokens only; files and metadata preserved |
| `GET /api/drive/storage/` | Own Drive quota (`limit`, `usage`, `usageInDrive`, `remaining_bytes`, `is_unlimited`) + snapshot saved |
| `POST /api/drive/upload/` | Multipart `file` (+ optional `filename`, `description`, `tags`) → uploader's own folder; 201 |
| `GET /api/drive/files/` | Unified gallery across both accounts (`connection`, `google_account_id`, `mime_type`, `ordering`, pagination) |
| `GET /api/drive/files/{id}/` | Screenshot metadata (gallery-scoped) |
| `GET /api/drive/files/{id}/preview/` | Inline stream through the backend using the source account |
| `GET /api/drive/files/{id}/download/` | Attachment download through the backend |

Errors are consistent JSON: `{"code": "...", "message": "..."}` —
401 `GOOGLE_REAUTH_REQUIRED`, 507 `STORAGE_QUOTA_EXCEEDED`,
400 `GOOGLE_NOT_CONNECTED` / `INVALID_FILE` / `INVALID_OAUTH_STATE` /
`GOOGLE_LOOPBACK_HOST_MISMATCH`,
415 `UNSUPPORTED_FILE_TYPE`, 413 `FILE_TOO_LARGE`,
429 `GOOGLE_RATE_LIMITED`, 404 `FILE_NOT_FOUND`, 403 `PERMISSION_DENIED`.

## 6. How to test

```bash
# from backend/ with the venv active, DATABASE_URL pointing at SQLite for speed:
DATABASE_URL=sqlite:///test.sqlite3 python manage.py test gdrive
```

The suite mocks all Google API calls (no real credentials needed) and covers
OAuth state/PKCE binding, refresh-token preservation and revocation, folder
reuse, quota math (including unlimited), upload ownership in both directions
(full Drive never spills into the other account), rate-limit vs quota error
mapping, unified gallery visibility, pagination, and preview/download using
the source connection.

To verify against real Google accounts: complete section 4 twice, upload one
screenshot as each user, confirm both appear in `GET /api/drive/files/` with
their own `source_google_email`, and that each file exists only in its
owner's Drive `ScreenshotLibrary` folder.


# simple
1. List Projects & Pick Your Project ID
```Bash
gcloud projects list
```
Verification: Confirm animearchive-517812 appears in the PROJECT_ID column.
2. Set Active Project
```Bash
gcloud config set project animearchive-517812
```
Verification: Terminal prints Updated property [core/project].
3. Enable Google Drive API
```Bash
gcloud services enable drive.googleapis.com
```
Verification: Command completes without error (or returns silently if already enabled).
4. Verify Drive API Is Enabled
```Bash
gcloud services list --enabled --filter="drive.googleapis.com"
```
Verification: Outputs drive.googleapis.com.
5. Generate GOOGLE_TOKEN_ENCRYPTION_KEY (Fernet Key)
```Bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
Verification: Prints a 44-character base64 string ending with =. (If needed first: pip install cryptography.)

# Running apptracker.fyi on Render

The app on Render's free plan, until it has users (decision 12). `render.yaml` at the repo root describes the two services. The database is created by hand.

```
browser ──► apptracker-web (static site, Render's CDN) ─┬─ /        the built frontend
                                                         └─ /api/*  apptracker-api (Docker)
                                                                       │  + the worker, in a thread
                                                                       ├──► Render Postgres 18
                                                                       └──► Resend (email)
```

| Part | Plan | Cost |
| --- | --- | --- |
| `apptracker-web` (static site) | Free | $0 |
| `apptracker-api` (web service) | Free: sleeps after ~15 idle minutes, so it calls itself every 10 (`APPTRACKER_KEEP_AWAKE_URL`: change it in `render.yaml` if the API's address changes). Uses about 744 of the 750 free hours a month: no room for a second free web service | $0 |
| `apptracker` database | Free for its first month, then the paid plan (backups included) | $0, then about $6–7 a month |
| Resend | Free tier (about 100 emails a day) | $0 |

Check Render's and Resend's pricing pages: plans change.

**Secrets** (the database URL, the Resend key) are typed only into Render's dashboard: never in chat, the repo, or a note.

## 1. The database

Render → **New → Postgres**:

- Name `apptracker`, region **Ohio** (the API must be in the same region to reach it privately), **PostgreSQL 18**, plan **Free**.
- Put a reminder in your calendar about 25 days later: **upgrade before the free month ends**, or the database and its data are deleted (step 8).

Nothing else to do: the API creates the tables the first time it starts (`app/migrate.py`).

## 2. Email: Resend

1. Sign up at resend.com → **Domains → Add domain** `apptracker.fyi`.
2. Cloudflare → DNS: add each record Resend shows (a TXT for DKIM, and an MX and a TXT for SPF on the `send` subdomain), **DNS only** (grey cloud). Wait until Resend shows the domain *Verified*.
3. Cloudflare → DNS, one more TXT record for DMARC: name `_dmarc`, value `v=DMARC1; p=none; rua=mailto:<your address>` (start with `p=none`, tighten later).
4. Don't create the API key yet: step 3 does, right before pasting it.

## 3. The services: the Blueprint

1. Render → **New → Blueprint** → connect GitHub and allow Render to read the `app-tracker` repository → branch `main`. Render reads `render.yaml` and lists `apptracker-api` and `apptracker-web`.
2. It asks for the secrets:
   - `APPTRACKER_DATABASE_URL`: the database's page → **Connect** → **Internal Database URL**.
   - `APPTRACKER_RESEND_API_KEY`: Resend → **API Keys → Create**, permission *Sending access*, domain `apptracker.fyi`. Copy it straight into Render; Resend shows it only once.
   - `APPTRACKER_ANTHROPIC_API_KEY` (optional): platform.claude.com → **API keys**, with a monthly spend limit. Without it, the agent that reads postings is off. Render doesn't ask for a variable added after the first deploy: add it by hand in `apptracker-api` → **Environment**.
   - `APPTRACKER_CLOUDFLARE_ACCOUNT_ID` and `APPTRACKER_CLOUDFLARE_API_TOKEN` (optional): the browser for pages drawn by a script. Cloudflare → **Create token** with only *Browser Run - Edit*. Without them, those pages can't be read. Added by hand, like the key above.
   - `APPTRACKER_CLOUDFLARE_AI_TOKEN` (optional): search by meaning in job descriptions. Another Cloudflare token of the same account, with only *Workers AI - Read* and *Workers AI - Edit*. Without it, the search uses exact words. Added by hand too.
3. **Apply.** The API builds from `backend/Dockerfile`, the frontend with `npm ci && npm run build`.
4. Check the API's address on its page. If it isn't `https://apptracker-api.onrender.com` (Render adds a suffix when a name is taken), change the `/api/*` rewrite in `render.yaml` to the real one, in a PR.
5. Open `https://<the API's address>/api/health`: it should answer `{"status":"ok","database":"ok","worker":"ok"}`. The API's **Logs** show the migrations applied and "Worker started inside the API".

## 4. apptracker.fyi

1. `apptracker-web` → **Settings → Custom Domains** → add `apptracker.fyi` and `www.apptracker.fyi`.
2. Cloudflare → DNS: the records Render shows (a `CNAME` for `www`, and for the apex a `CNAME` Cloudflare flattens, or the `A` record Render gives), **DNS only**. No other `A` record must remain for these names.
3. Wait until Render shows both domains *Verified* with a certificate.

The API refuses changes from any other address (`APPTRACKER_PUBLIC_ORIGIN=https://apptracker.fyi`, the CSRF check), so test on apptracker.fyi, not on the `onrender.com` address.

## 5. Try it

On https://apptracker.fyi: sign up with your own address, open the confirmation email, add an application, an event and a note, sign out and back in, and reset your password once.

```sh
curl -sI https://apptracker.fyi | grep -i -E "strict-transport|content-security"
```

## 6. Three things to check once, on Render itself

These can't be tested locally:

1. **Signing in works through the rewrite** (the cookie and the `Origin` header reach the API): step 5 proves it.
2. **A cold start:** after 20 idle minutes, open the site. The first API call may wait up to a minute; if it fails instead of waiting, note it.
3. **Rate limits see the real address.** Run `curl -s https://apptracker.fyi/api/health -H "X-Forwarded-For: 192.0.2.1"`, then look at the API's log line for that request. Your own public address there is right. `192.0.2.1` means a client can fake its address and dodge the rate limits: report it, it needs a fix in the code.

## 7. Updating

Merge to `main`: Render redeploys both services, and the API applies new migrations when it starts.

## 8. Before the free database ends

The database's page → **Upgrade** to the smallest paid plan. The data stays; daily backups start.

## When something is wrong

- **The site loads but nothing works:** `apptracker-api` → **Logs**. A missing setting stops it at startup with the setting's name.
- **No emails:** the API's logs for `Resend HTTP …`. `401`/`403` is the key or an unverified domain: fix it in Render or Resend, and the waiting emails are retried (for about 2.5 hours).
- **Health answers 503:** `database` unreachable (check the database's page), or `worker` stopped (the logs show why; Render restarts the service).
- **Restart:** the service → **Manual Deploy → Restart service**.

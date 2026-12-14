# Running apptracker.fyi on AWS

The whole app on one EC2 server with Docker Compose (hld.md, section 6):

```
internet ──► web (Caddy: HTTPS on 80/443) ─┬─ /        the built frontend
                                            └─ /api/*  api ──► db (Postgres 19)
private network only:                 worker ──┴──► Amazon SES (email)
nightly: backup.sh ──► Amazon S3
```

| File | What it is |
| --- | --- |
| `compose.yaml` | Every service. Only `web` publishes ports (80, 443) |
| `Caddyfile` | HTTPS for `DOMAIN`, `www` → `DOMAIN`, HSTS, the Content-Security-Policy |
| `.env.example` | The settings `.env` needs (names only) |
| `deploy.sh` | Build the checked-out code and restart what changed |
| `backup.sh` | Dump the database and upload it to S3 |

Everything is in **ca-central-1 (Canada Central)**. Estimated cost: about $20 a month (a `t4g.small`, its disk and public address; SES and S3 cost cents at this volume). Check the AWS pricing pages before launching.

The old app keeps running on its own server until step 8, so going back is a DNS change.

## 1. Account safety (once)

1. Root user: MFA on. Daily work happens as an IAM user (or IAM Identity Center), also with MFA.
2. Billing → Budgets: a monthly budget (e.g. $35) with an email alert at 80%.
3. On the Mac, sign in the CLI for read-only checks: `aws login --region ca-central-1`.

## 2. The server's role

IAM → Roles → Create role → trusted entity **EC2** → name it `apptracker-server`, with this inline policy (replace `<account>` and `<bucket>`; the bucket is created in step 9):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "SendEmailAsTheDomain",
      "Effect": "Allow",
      "Action": "ses:SendEmail",
      "Resource": "arn:aws:ses:ca-central-1:<account>:identity/apptracker.fyi"
    },
    {
      "Sid": "AddBackupsOnly",
      "Effect": "Allow",
      "Action": "s3:PutObject",
      "Resource": "arn:aws:s3:::<bucket>/daily/*"
    }
  ]
}
```

The server can send email as the domain and **add** backups. It can't read, list or delete them, and it holds no key: boto3 and the AWS CLI get short-lived credentials from the role.

## 3. Email: Amazon SES

1. SES (ca-central-1) → Identities → Create identity → **Domain** `apptracker.fyi`, Easy DKIM (RSA 2048).
2. Cloudflare → DNS: add the **3 CNAME records** SES shows, as **DNS only** (grey cloud). The identity turns *Verified* within minutes to hours.
3. Cloudflare → DNS, two TXT records:
   - `apptracker.fyi`: `v=spf1 include:amazonses.com ~all`
   - `_dmarc.apptracker.fyi`: `v=DMARC1; p=none; rua=mailto:<your address>` (start with `p=none`, tighten later)
4. Until SES is out of the **sandbox**, it only sends to verified addresses: verify your own (Identities → Create identity → Email address) for testing.
5. Account dashboard → **Request production access**: transactional email (confirmations, password resets, interview reminders), about 50 a day, bounces handled by the app marking the email failed. Approval takes about a day.

## 4. The server

EC2 → Launch instance:

- Amazon Linux 2023, **arm64**, **t4g.small**, a 30 GB gp3 disk.
- A new key pair. Keep the `.pem` file private: it's the only way in.
- Security group: **80 and 443 from anywhere** (TCP; plus UDP 443 for HTTP/3), **22 from My IP** only. Never open 5432.
- Advanced details: IAM instance profile **`apptracker-server`**, metadata **IMDSv2 required**, metadata response **hop limit 2**. The worker runs in a container, one network hop further than the server itself: with the default limit of 1, it can't get the role's credentials and SES sending fails.

Then Elastic IPs → allocate one → associate it with the instance (the address survives restarts).

On the server (`ssh -i key.pem ec2-user@<elastic ip>`):

```sh
sudo dnf update -y
sudo dnf install -y docker git cronie
sudo systemctl enable --now docker crond
sudo usermod -aG docker ec2-user

# Docker Compose and Buildx plugins (Amazon Linux ships Docker without them)
P=/usr/local/lib/docker/cli-plugins
sudo mkdir -p $P
sudo curl -sSL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-aarch64 -o $P/docker-compose
BX=$(curl -s https://api.github.com/repos/docker/buildx/releases/latest | grep -m1 '"tag_name"' | cut -d'"' -f4)
sudo curl -sSL "https://github.com/docker/buildx/releases/download/$BX/buildx-$BX.linux-arm64" -o $P/docker-buildx
sudo chmod +x $P/docker-compose $P/docker-buildx

# 2 GB of swap: building the frontend needs more memory than the running app
sudo dd if=/dev/zero of=/swapfile bs=1M count=2048
sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile swap swap defaults 0 0' | sudo tee -a /etc/fstab
exit
```

`exit` logs you out: the `docker` group applies from the next login.

## 5. The code

The repository is private, so the server gets a **read-only deploy key**:

```sh
ssh-keygen -t ed25519 -N '' -f ~/.ssh/apptracker_deploy -C apptracker-server
cat ~/.ssh/apptracker_deploy.pub
```

GitHub → the repository → Settings → Deploy keys → Add, paste it, **leave "Allow write access" off**. Then:

```sh
printf 'Host github.com\n  IdentityFile ~/.ssh/apptracker_deploy\n' >> ~/.ssh/config
git clone git@github.com:jnb21/app-tracker.git ~/apptracker
```

## 6. Settings

```sh
cd ~/apptracker/deploy/aws
cp .env.example .env && chmod 600 .env
openssl rand -hex 32   # use it as POSTGRES_PASSWORD
nano .env
```

Until SES has left the sandbox, `EMAIL_SENDER=console` keeps emails in the worker's log (`docker compose logs worker`).

## 7. Start it, and rehearse on a test address

Before moving apptracker.fyi, rehearse on a spare name so the old app stays untouched:

1. Cloudflare: an `A` record `next.apptracker.fyi` → the Elastic IP, **DNS only**.
2. In `.env`: `DOMAIN=next.apptracker.fyi`.
3. `./deploy.sh`, then `docker compose logs web` until Caddy reports the certificate.
4. On https://next.apptracker.fyi: sign up with your verified address, confirm, add an application, an event and a note, sign out and back in.
5. `curl -sI https://next.apptracker.fyi | grep -i strict` shows HSTS.

## 8. Moving apptracker.fyi

1. **Keep the old app's data:** on the old server, run its own `backup.sh` one last time (and keep a copy on your Mac). The new app starts empty (decision 8).
2. Cloudflare: lower the TTL of `apptracker.fyi` and `www` to 5 minutes, a day before.
3. In `.env`: `DOMAIN=apptracker.fyi`, then `./deploy.sh`.
4. Cloudflare: point `apptracker.fyi` and `www` at the new Elastic IP. Caddy gets the certificates within a minute of DNS answering with it.
5. Check the site. To go back: point the records at the old address again.
6. Keep the old server stopped (not terminated) for a week, then terminate it and release its Elastic IP. Delete `next.apptracker.fyi`.

## 9. Nightly backups to S3

1. S3 → Create bucket (ca-central-1): Block all public access **on**, Bucket Versioning **on**, default encryption on. Management → Lifecycle rule for prefix `daily/`: expire current versions after 30 days, delete noncurrent versions after 30 days.
2. Put the bucket's name in the role's policy (step 2).
3. `crontab -e` on the server (03:00 Toronto = 08:00 UTC in winter, 07:00 in summer):

   ```
   0 8 * * * BACKUP_BUCKET=<bucket> /home/ec2-user/apptracker/deploy/aws/backup.sh >> /home/ec2-user/backup.log 2>&1
   ```

4. Run it once by hand, and **test a restore** before trusting it: download the file from the S3 console to your Mac, then
   `docker compose exec -T db sh -c 'createdb -U "$POSTGRES_USER" restore_test && pg_restore -U "$POSTGRES_USER" -d restore_test --no-owner' < the.dump`
   in the local stack, and look at the tables.

## Updating

```sh
cd ~/apptracker && git pull && deploy/aws/deploy.sh
```

## When something is wrong

```sh
cd ~/apptracker/deploy/aws
docker compose ps                         # which service is down
docker compose logs -f --tail 100 api     # or worker, web, db
docker compose restart api
df -h && docker system df                 # disk space
```

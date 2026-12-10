# Deployment

How to put OPDly on AWS and keep it running. The shape and the reasons are in [D-0020](decisions/0020-hosting.md). Local development is in [development](development.md).

> **Before real patient data goes in**, every item of the [pre-release checklist](roadmap.md#pre-release-checklist) must be done. Hosting covers the "First deployment" items; the data protection items (consent notice, breach process, the agreement with the clinic, erasure requests) are not code and are still open.

## What gets made

| Piece | Where | What it is |
|---|---|---|
| Server | EC2, `t3a.small` | Caddy, the backend, the extraction service and Redis, in Docker (`deploy/compose.yaml`) |
| Database | RDS PostgreSQL 17 | All clinical data. Encrypted, 14 days of point-in-time backups, deletion protection |
| Scans | S3 | Private, encrypted, uploaded and viewed through signed links |
| Jobs | SQS | Job IDs for the extraction service, with a dead-letter queue |
| Activity log | DynamoDB | Append-only, time to live 3 years, point-in-time recovery |
| Images | ECR | `opdly-<environment>-backend`, `-extraction`, `-web`, tagged by commit |
| Settings and secrets | SSM Parameter Store | `/opdly/<environment>/…`, read at each deploy |
| Logs | CloudWatch Logs | `/opdly/<environment>`, one stream per container, 30 days |

The code for it: `infra/` (Terraform), `Dockerfile` (the three images), `deploy/` (what runs on the server), `.github/workflows/` (CI and the deploy).

## What you need
- An AWS account, and the AWS CLI signed in to it as someone who may create these resources.
- Terraform 1.10 or later.
- A domain or subdomain for the clinic, e.g. `opd.example.in`, whose DNS you can change.
- The repository on GitHub, with Actions turned on.

## Before the first apply: a bucket for Terraform's state
Terraform's state holds the database password and the app's secrets, so it lives in a private, encrypted, versioned bucket, made once by hand:
```sh
aws s3api create-bucket --bucket opdly-terraform-state-<something-unique> --region ap-south-1 \
  --create-bucket-configuration LocationConstraint=ap-south-1
aws s3api put-bucket-versioning --bucket opdly-terraform-state-<something-unique> \
  --versioning-configuration Status=Enabled
aws s3api put-public-access-block --bucket opdly-terraform-state-<something-unique> \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
```
New buckets are encrypted by default. Then:
```sh
cd infra
cp backend.hcl.example backend.hcl            # set the bucket's name
cp terraform.tfvars.example terraform.tfvars  # set the domain and emails
terraform init -backend-config=backend.hcl
```
Both copies are git-ignored. Commit `.terraform.lock.hcl`, which `init` makes.

## First deployment
1. **Make the infrastructure.**
   ```sh
   terraform plan
   terraform apply
   ```
   If the account already has GitHub's sign-in provider, add `create_github_oidc_provider = false` to `terraform.tfvars`. With `alert_email` set, AWS sends a message to confirm the alarm emails: click its link.
2. **Point the domain at the server.** Add an `A` record for the domain with the `server_address` output. Caddy gets its certificate once the domain reaches the server, on the first deploy.
3. **Tell GitHub where to deploy.** In the repository's Settings → Environments, make an environment called `production`, limited to the `main` branch. Add each entry of the `github_environment_variables` output as a variable of that environment (`terraform output github_environment_variables`). They are names and addresses, not secrets.
4. **Deploy.** Push to `main` and wait for CI, then run the **Deploy** workflow from the Actions tab. It builds and pushes the images, and on the server fetches the settings, migrates the database, starts everything and waits for the backend. The first deploy takes a few minutes, most of it building the images.
5. **Make the clinic.** Open a shell on the server and create the clinic and its doctor's login:
   ```sh
   aws ssm start-session --target <server_instance_id output>
   sudo -i
   cd /opt/opdly && docker compose --env-file instance.env exec backend \
     python manage.py setup_clinic --name "<Clinic name>" --slug <join-link> \
       --doctor <username> --doctor-name "<Full name>" --starter-lists
   ```
   It asks for the doctor's password. `--starter-lists` adds common OPD medicines, tests, procedures and sets without doses or prices. For yourself, an admin login for the admin panel at `/admin`, where nurses' logins are added:
   ```sh
   docker compose --env-file instance.env exec backend python manage.py createsuperuser
   ```
   Give each nurse a login with the clinic and the role "nurse" filled in.
6. **Check it.** Open `https://<domain>`, log in as the doctor, and go through Settings. Patients join at `https://<domain>/join/<join-link>`; the waiting-room screen is at `/display`.

`seed_demo` refuses to run on the server: its logins share a password written in the code.

## Day to day

### Deploying a change
Merge to `main`, wait for CI, run the **Deploy** workflow. Screens reconnect within seconds of the restart. Migrations run before the new backend starts, while the old one still serves, so a migration that removes or renames a column needs two deploys: first code that no longer uses it, then the migration.

To go back to an earlier version, open that version's Deploy run in the Actions tab and choose **Re-run all jobs**: its images are already in the registry, so it only deploys them (the last 30 builds and 90 days of deploy files are kept). Migrations aren't undone by this.

### Logs
CloudWatch → Log groups → `/opdly/<environment>`, one stream per container (`opdly-backend-1`, …). From a terminal:
```sh
aws logs tail /opdly/prod --follow --since 1h
```
On the server, `docker compose --env-file instance.env ps` and `… logs backend` work too.

### Housekeeping
Every hour the server deletes uploads abandoned for a day (`clean_pending_scans`) and sends activity log entries still waiting in PostgreSQL to DynamoDB (`send_activity`). `systemctl status opdly-housekeeping.timer` shows when it last ran.

### Restoring the database
RDS can restore the database as it was at any minute of the last 14 days, as a new database: RDS → Databases → `opdly-prod` → Actions → Restore to point in time. Then change the `DATABASE_URL` parameter in Parameter Store to the new address and deploy again. A restore never overwrites the database in use.

### Changing a setting or a secret
Change it in Parameter Store under `/opdly/<environment>/` (or in `infra/settings.tf`, then `terraform apply`), then deploy: each deploy reads them afresh. Changing `DJANGO_SECRET_KEY` logs everyone out.

### Replacing the server
The server holds nothing that isn't elsewhere, except Caddy's certificate, which it gets again. `terraform apply -replace=aws_instance.server` makes a new one with the same address; run the Deploy workflow straight after.

## What isn't covered yet
- Error tracking (Sentry) and browser tests (Playwright), both in [D-0006](decisions/0006-tech-stack.md).
- A staging copy: the same Terraform with `environment = "staging"` and its own state key and domain makes one.
- Redundancy: one server and a database in one zone ([D-0020](decisions/0020-hosting.md)).

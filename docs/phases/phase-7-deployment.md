# Phase 7: Container and CI/CD deployment

## Goal

A push to `main` builds a Docker image, pushes it to Amazon ECR and replaces the running container on an EC2 instance. After the one-time setup in this document, you deploy by pushing code.

## Files

- `Dockerfile`: `python:3.12-slim`, copies only `app/` and `worker/`, runs as non-root user `atlas` (UID 10001), serves on port 8000
- `.dockerignore`: keeps `.env`, `.venv`, `.git` and `docs/` out of the build context
- `.github/workflows/cicd.yaml`: the three-job pipeline

## The pipeline

```text
git push main
   │
   ▼
integration (GitHub-hosted)        python -m compileall -q app worker scripts
   │
   ▼
build-and-push-ecr-image           docker build, tag :<commit SHA>, push to ECR
(GitHub-hosted)
   │
   ▼
continuous-deployment              docker pull, check secrets, remove old container,
(self-hosted runner on EC2,        docker run new one on port 8000, curl / to verify,
 label atlas-ec2)                  prune old images
```

The workflow skips commits that change only `README.md`. You can also start it by hand from the Actions tab (`workflow_dispatch`).

## Values used in this document

| Name                  | Value in this project                       |
| --------------------- | ------------------------------------------- |
| AWS region            | `ap-southeast-2` (the S3 bucket's region) |
| ECR repository        | `atlas-enterprise-ai`                     |
| Container name on EC2 | `atlas-enterprise-ai`                     |
| GitHub repository     | `Sourav692/ATLAS-Enterprise-AI`           |
| GitHub environment    | `production`                              |
| Runner label          | `atlas-ec2`                               |

If you change any of these, change them everywhere they appear below.

## Before you start

- Phases 1 to 6 pass locally.
- **Your AWS account has finished verification.** In Phase 3, Bedrock returned `Your account is currently being verified`. ECR and EC2 can be blocked in the same way. If a command below fails with a verification message, wait for AWS to finish and retry.
- On your Mac: Docker Desktop running, AWS CLI v2 (`aws --version`), GitHub CLI logged in (`gh auth status`).

## Security warning: public repository with a self-hosted runner

This repository is public, and the deploy job runs on your own EC2 instance. Anyone who can make a workflow run on that runner can run commands on the instance and read the secrets passed to it.

The current workflow only runs on a push to `main` or a manual run. Forks cannot trigger it with a pull request, because there is no `pull_request` trigger. Keep it that way:

- Never add a `pull_request` or `pull_request_target` trigger to a workflow that uses `runs-on: [self-hosted, ...]`.
- In **Settings → Actions → General → Fork pull request workflows**, select **Require approval for all external contributors**.
- In **Settings → Environments → production**, add yourself under **Required reviewers**. Each deploy then waits for your approval.
- The safer option is to make the repository private.

---

## Step 1. Test the image locally

This step catches Docker problems before they reach CI.

1. Fix the Python version mismatch. CI uses 3.11, but the Dockerfile uses 3.12. In `.github/workflows/cicd.yaml`, change:

   ```yaml
   python-version: "3.11"
   ```

   to:

   ```yaml
   python-version: "3.12"
   ```
2. Build the image from the repo root:

   ```bash
   docker build -t atlas-enterprise-ai:local .
   ```

   This takes a few minutes the first time. Your Mac builds an `arm64` image. That is fine for this test. CI builds the `amd64` image that EC2 runs.
3. Stop your local `uvicorn` first, because both use port 8000. Then run the image with your `.env` mounted as a file:

   ```bash
   docker run --rm --name atlas-local -p 8001:8000 \
     -v "$PWD/.env:/srv/.env:ro" \
     atlas-enterprise-ai:local
   ```

   Use `-v`, not `--env-file .env`. Docker's `--env-file` reads `KEY = "value"` literally, including the spaces and quotes, and your `.env` uses that style. Mounting the file lets the app parse it the same way it does locally.
4. In a second terminal:

   ```bash
   curl -s http://127.0.0.1:8000/health/live
   curl -s http://127.0.0.1:8000/health/ready
   ```

   Expect `{"status":"alive"}` and `{"status":"ready"}`. Open http://127.0.0.1:8000 and ask one question.
5. Stop the container with Ctrl+C.

**Pass:** both health checks return 200 and a question gets an answer.

## Step 2. Create the ECR repository

1. Create the repository:

   ```bash
   aws ecr create-repository \
     --repository-name atlas-enterprise-ai \
     --region ap-southeast-2 \
     --image-scanning-configuration scanOnPush=true
   ```

   The output contains `repositoryUri`, for example `123456789012.dkr.ecr.ap-southeast-2.amazonaws.com/atlas-enterprise-ai`. The workflow builds this URI itself, so you only need the name.
2. Keep at most 10 images, so storage costs stay low:

   ```bash
   aws ecr put-lifecycle-policy \
     --repository-name atlas-enterprise-ai \
     --region ap-southeast-2 \
     --lifecycle-policy-text '{"rules":[{"rulePriority":1,"description":"keep last 10","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":10},"action":{"type":"expire"}}]}'
   ```

**Pass:** `aws ecr describe-repositories --region ap-southeast-2` lists `atlas-enterprise-ai`.

## Step 3. Give the IAM user ECR permissions

The workflow uses the same access keys as your `.env` (IAM user `atlas`). GitHub uses them to push to ECR, the EC2 runner uses them to pull from ECR, and the container uses them for S3.

1. In the AWS console, open **IAM → Users → atlas → Permissions → Add permissions → Attach policies directly**.
2. Attach **AmazonEC2ContainerRegistryPowerUser**. It allows login, push and pull for ECR. It does not allow deleting repositories.
3. Keep the existing S3 permissions on the bucket.
4. Check it from your Mac:
   ```bash
   aws ecr get-login-password --region ap-southeast-2 | \
     docker login --username AWS --password-stdin \
     "$(aws sts get-caller-identity --query Account --output text).dkr.ecr.ap-southeast-2.amazonaws.com"
   ```

**Pass:** the command prints `Login Succeeded`.

## Step 4. Launch the EC2 instance

1. Open **EC2 → Instances → Launch instances** in region **Asia Pacific (Sydney) ap-southeast-2**.
2. Fill in:

   | Field         | Value                                                                                               |
   | ------------- | --------------------------------------------------------------------------------------------------- |
   | Name          | `atlas-ec2`                                                                                       |
   | AMI           | Ubuntu Server 24.04 LTS, **64-bit (x86)**                                                     |
   | Instance type | `t3.small` (2 GB RAM). `t3.micro` has 1 GB and can run out of memory.                           |
   | Key pair      | Create new, name `atlas-ec2`, type RSA, format `.pem`. The browser downloads `atlas-ec2.pem`. |
   | Storage       | 20 GiB gp3                                                                                          |
3. Under **Network settings → Edit**, create a security group `atlas-sg` with two inbound rules:

   | Type       | Port | Source | Why                              |
   | ---------- | ---- | ------ | -------------------------------- |
   | SSH        | 22   | My IP  | You connect to set up the runner |
   | Custom TCP | 8000 | My IP  | You open the app in the browser  |

   Do not open 8000 to `0.0.0.0/0`. The app has no login yet (Phase 8), so anyone who can reach it acts as an admin.
4. Click **Launch instance**. When **Instance state** is `Running`, copy the **Public IPv4 address**. This document calls it `EC2_IP`.
5. Connect from your Mac:

   ```bash
   chmod 400 ~/Downloads/atlas-ec2.pem
   ssh -i ~/Downloads/atlas-ec2.pem ubuntu@EC2_IP
   ```

**Pass:** you get an `ubuntu@ip-...` prompt.

The public IP changes when you stop and start the instance. To keep a fixed address, allocate an **Elastic IP** and associate it with the instance.

## Step 5. Install Docker and the AWS CLI on EC2

Run these in the EC2 SSH session:

1. Install Docker, then let the `ubuntu` user run it without `sudo`:

   ```bash
   sudo apt-get update
   sudo apt-get install -y docker.io unzip curl
   sudo systemctl enable --now docker
   sudo usermod -aG docker ubuntu
   ```
2. Install AWS CLI v2:

   ```bash
   curl -sSL "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o awscliv2.zip
   unzip -q awscliv2.zip
   sudo ./aws/install
   rm -rf aws awscliv2.zip
   ```
3. Log out and back in, so the `docker` group membership takes effect:

   ```bash
   exit
   ssh -i ~/Downloads/atlas-ec2.pem ubuntu@EC2_IP
   ```
4. Check both tools:

   ```bash
   docker run --rm hello-world
   aws --version
   ```

**Pass:** `Hello from Docker!` and `aws-cli/2.x`. If `docker` says `permission denied ... docker.sock`, you did not log out and back in.

You do not need to run `aws configure` on EC2. The workflow passes the keys to each job.

## Step 6. Register the GitHub self-hosted runner

1. In the browser, open **github.com/Sourav692/ATLAS-Enterprise-AI → Settings → Actions → Runners → New self-hosted runner**.
2. Select **Linux** and architecture **x64**. GitHub shows a block of commands with a one-time token. The token expires after one hour.
3. In the EC2 SSH session, run the **Download** commands from that page. They look like this, with the version GitHub shows:

   ```bash
   mkdir actions-runner && cd actions-runner
   curl -o actions-runner-linux-x64-<version>.tar.gz -L https://github.com/actions/runner/releases/download/v<version>/actions-runner-linux-x64-<version>.tar.gz
   tar xzf ./actions-runner-linux-x64-<version>.tar.gz
   ```
4. Run the **Configure** command from the page:

   ```bash
   ./config.sh --url https://github.com/Sourav692/ATLAS-Enterprise-AI --token <TOKEN>
   ```

   Answer the prompts:

   | Prompt            | Answer                  |
   | ----------------- | ----------------------- |
   | Runner group      | Press Enter (Default)   |
   | Runner name       | `atlas-ec2`           |
   | Additional labels | `atlas-ec2`           |
   | Work folder       | Press Enter (`_work`) |

   The runner gets the labels `self-hosted`, `Linux`, `X64` and `atlas-ec2`. These match `runs-on: [self-hosted, linux, x64, atlas-ec2]`, because label matching ignores case.
5. Install the runner as a service, so it keeps running after you log out and after a reboot:

   ```bash
   sudo ./svc.sh install ubuntu
   sudo ./svc.sh start
   sudo ./svc.sh status
   ```

**Pass:** `status` shows `active (running)`, and **Settings → Actions → Runners** shows `atlas-ec2` as **Idle** with a green dot.

If jobs later fail with `permission denied ... docker.sock`, the service started before `ubuntu` joined the `docker` group. Restart it from `~/actions-runner` with `sudo ./svc.sh stop && sudo ./svc.sh start`.

## Step 7. Create the `production` environment and its secrets

The workflow reads every value from secrets in a GitHub environment named `production`. The **Validate Application Secrets** step fails if any of them is missing or empty.

1. Create the environment. Run this on your Mac, in the repo root:

   ```bash
   gh api -X PUT repos/Sourav692/ATLAS-Enterprise-AI/environments/production
   ```

   Or use **Settings → Environments → New environment → production**.
2. Upload the secrets from your `.env`. This script parses `.env` the same way the app does, so quotes and spaces are removed. It fills in defaults for keys your `.env` does not have, and sends each value through stdin, so values never appear in your shell history:

   ```bash
   source .venv/bin/activate
   python - <<'PY'
   import subprocess
   from dotenv import dotenv_values

   env = {k: (v or '').strip() for k, v in dotenv_values('.env').items()}
   defaults = {
       'PINECONE_INDEX_NAME': 'atlas-enterprise-ai-index',
       'EMBED_MODEL': 'openai/text-embedding-3-small',
       'CHAT_MODEL': 'amazon/nova-lite-v1',
       'EMBED_DIM': '1024',
       'PINECONE_CLOUD': 'aws',
       'PINECONE_REGION': 'us-east-1',
       'PINECONE_READY_TIMEOUT': '180',
       'RIUS_SERVICE_NAME': 'atlas-ai-enterprise',
       'RIUS_DISABLED': 'false',
       'RIUS_CAPTURE_CONTENT': 'false',
       'HITL_ENABLED': 'true',
       'MEMORY_TURNS': '6',
       'ECR_REPOSITORY_NAME': 'atlas-enterprise-ai',
   }
   required = [
       'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_REGION', 'S3_BUCKET',
       'OPENROUTER_API_KEY', 'EMBED_MODEL', 'CHAT_MODEL', 'EMBED_DIM',
       'PINECONE_API_KEY', 'PINECONE_INDEX_NAME', 'PINECONE_CLOUD', 'PINECONE_REGION',
       'PINECONE_READY_TIMEOUT', 'DATABASE_URL',
       'RIUS_API_KEY', 'RIUS_SERVICE_NAME', 'RIUS_DISABLED', 'RIUS_CAPTURE_CONTENT',
       'HITL_ENABLED', 'MEMORY_TURNS', 'ECR_REPOSITORY_NAME',
   ]
   for key in required:
       value = env.get(key) or defaults.get(key)
       if not value:
           raise SystemExit(f'Missing {key}: add it to .env first')
       subprocess.run(['gh', 'secret', 'set', key, '--env', 'production'],
                      input=value, text=True, check=True)
       print('set', key)
   PY
   ```
3. List the secrets to confirm. GitHub never shows the values:

   ```bash
   gh secret list --env production
   ```

**Pass:** 21 secrets are listed.

Notes:

- `RIUS_API_KEY` must not be empty, even if you set `RIUS_DISABLED=true`, because the validate step checks every secret. Use any placeholder text in that case.
- `ECR_REPOSITORY_NAME` is the repository name only (`atlas-enterprise-ai`), not the full URI.
- After you change a value in `.env`, run the script again. It overwrites the old secrets.

## Step 8. Allow browser uploads from EC2

The browser now loads the app from `http://EC2_IP:8000`, so S3 must accept uploads from that origin.

1. Open **S3 → atlas-enterprise-rag-1991 → Permissions → Cross-origin resource sharing (CORS) → Edit**.
2. Add the EC2 origin to `AllowedOrigins`:
   ```json
   [
     {
       "AllowedHeaders": ["*"],
       "AllowedMethods": ["PUT"],
       "AllowedOrigins": [
         "http://127.0.0.1:8000",
         "http://localhost:8000",
         "http://EC2_IP:8000"
       ],
       "ExposeHeaders": ["ETag"],
       "MaxAgeSeconds": 3000
     }
   ]
   ```
3. Click **Save changes**.

Update this rule whenever the public IP changes, or use an Elastic IP.

## Step 9. Run the pipeline

1. Commit and push the Phase 7 changes (the Python version fix and `.dockerignore`) to `main`:

   ```bash
   git add .github/workflows/cicd.yaml .dockerignore
   git commit -m "Prepare CI/CD deployment"
   git push origin main
   ```

   A push that changes only `README.md` does not start the workflow. To run it without a code change, use **Actions → Atlas Enterprise AI CI/CD → Run workflow**.
2. Watch the run:

   ```bash
   gh run watch
   ```

   Or open the **Actions** tab. If you added a required reviewer to `production`, approve the deployment when the run asks for it.
3. Expect three green jobs: **Continuous Integration**, **Continuous Delivery** and **Continuous Deployment**. The last step of the deploy job prints `Atlas Enterprise AI deployed successfully`.

The first run takes longer, because the image build downloads every Python package and EC2 pulls the full image.

## Step 10. Verify the deployment

1. From your Mac:

   ```bash
   curl -s http://EC2_IP:8000/health/live
   curl -s http://EC2_IP:8000/health/ready
   ```

   Expect `{"status":"alive"}` and `{"status":"ready"}`.
2. On EC2, check the container:

   ```bash
   docker ps --filter name=atlas-enterprise-ai
   docker logs --tail 50 atlas-enterprise-ai
   ```

   The log should include `Rius observability enabled` and `Uvicorn running on http://0.0.0.0:8000`.
3. Open `http://EC2_IP:8000` in the browser and repeat the Phase 6 test script. It covers upload, a question with sources, the guardrail, approval and metrics.
4. Confirm the running image is the commit you pushed. On EC2:

   ```bash
   docker inspect atlas-enterprise-ai --format '{{.Config.Image}}'
   ```

   On your Mac:

   ```bash
   git rev-parse HEAD
   ```

   The tag at the end of the image name must equal the commit SHA.

## Deliverables

| #   | Deliverable                            | How to check it                                                                                          |
| --- | -------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| 7.1 | Image builds and runs locally          | Step 1: both health checks return 200                                                                    |
| 7.2 | ECR repository with a lifecycle policy | Step 2: `describe-repositories` lists it. After Step 9, ECR shows an image tagged with the commit SHA. |
| 7.3 | IAM user can push and pull ECR images  | Step 3: `Login Succeeded`                                                                              |
| 7.4 | EC2 instance with Docker and AWS CLI   | Step 5: `hello-world` runs without `sudo`                                                            |
| 7.5 | Self-hosted runner online              | Step 6: `atlas-ec2` shows as Idle                                                                      |
| 7.6 | Production secrets                     | Step 7: 21 secrets listed, and the "Validate Application Secrets" step passes                            |
| 7.7 | Green pipeline                         | Step 9: all three jobs pass on a push to `main`                                                        |
| 7.8 | Live app                               | Step 10: `/health/ready` returns 200 on `EC2_IP` and the Phase 6 script works there                  |

## Day-to-day use

- **Deploy:** push to `main`.
- **Roll back:** open an earlier successful run in **Actions** and click **Re-run all jobs**. It deploys that run's commit SHA. The image is still in ECR if it is among the last 10.
- **Read logs:** `ssh` to EC2 and run `docker logs -f atlas-enterprise-ai`.
- **Save money:** stop the instance in the EC2 console when you are not using it. On boot, the container restarts (`--restart unless-stopped`) and so does the runner service. The public IP changes unless you use an Elastic IP.

## Troubleshooting

| Symptom                                                                   | Cause and fix                                                                                                                                                                         |
| ------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Deploy job stays at "Waiting for a runner to pick up this job"            | The runner is offline or the labels do not match. Run `sudo ./svc.sh status` in `~/actions-runner` and check the `atlas-ec2` label in **Settings → Actions → Runners**. |
| `permission denied while trying to connect to the Docker daemon socket` | The runner service started before `ubuntu` joined the `docker` group. Run `sudo ./svc.sh stop && sudo ./svc.sh start`.                                                          |
| `::error::Missing Environment Secret: X`                                | Secret `X` is missing or empty in the `production` environment. Run the Step 7 script again.                                                                                      |
| `Login to Amazon ECR` fails, or `no basic auth credentials`           | The IAM user lacks ECR permissions (Step 3), or the `AWS_REGION` secret is wrong.                                                                                                   |
| `aws: command not found` on the runner                                  | The AWS CLI is not installed on EC2 (Step 5).                                                                                                                                         |
| `Container is not running`                                              | The app crashed on start. The job prints `docker logs`. Common causes: a wrong `DATABASE_URL`, or a suspended Render database.                                                    |
| `/health/ready` returns 503                                             | The container cannot reach PostgreSQL. Check the `DATABASE_URL` secret and that the Render database is awake.                                                                       |
| Browser upload shows `Failed to fetch`                                  | The S3 CORS rule does not include `http://EC2_IP:8000` (Step 8).                                                                                                                    |
| `curl: (7) Failed to connect` from your Mac                             | The security group does not allow port 8000 from your current IP. Home IPs change. Edit the inbound rule.                                                                             |
| `no space left on device`                                               | Old images filled the disk. On EC2 run `docker system prune -af`, then re-run the workflow.                                                                                         |

## Watch out for

- CI checks syntax only. It does not run tests or start the app. Phase 8 adds tests.
- The pipeline passes long-lived AWS keys into the container. An IAM instance role on EC2 is safer: attach a role with S3 and ECR read access, then remove the AWS keys from the `docker run` step.
- Deployment stops the old container before it starts the new one, so each deploy has a short outage.
- The app serves plain HTTP on port 8000. For a public URL, put it behind a load balancer or a reverse proxy with HTTPS.

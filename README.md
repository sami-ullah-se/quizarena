# QuizArena

A quiz game with multiple-choice questions on **DevOps, Machine Learning, Artificial Intelligence and
Computer Science**. Every student answers exactly **10 questions**. Play alone, or start a room, share its
code (for example `QZ-4821`) and race your friends: each player gets a different question at any moment,
and a live leaderboard shows who is ahead.

CSC418 DevOps for Cloud Computing, semester project. No AI or external APIs at runtime.

## Architecture

```mermaid
flowchart LR
  dev[Push to GitHub] -->|webhook| jenkins[Jenkins VM]
  jenkins -->|image| hub[Docker Hub]
  jenkins -->|kubectl apply| aks
  hub --> aks
  user[Browser] -->|public IP, port 80| app
  subgraph aks[Azure AKS, namespace quizarena]
    app[quizarena: FastAPI, 2 to 5 pods, HPA] --> pg[(PostgreSQL + disk)]
    app --> redis[(Redis)]
  end
```

| Part | Stores |
|---|---|
| **PostgreSQL** | The question bank and the finished match results (history) |
| **Redis** | Live game state: rooms, each player's shuffled question queue, question locks, leaderboards |

**How players never get the same question at the same time:** each player has a shuffled queue
(Redis list). To serve a question, the app runs `SET room:{code}:lock:{id} <player> NX EX 20`. Only one
player can get that lock. Everybody else skips to the next question in their queue. The lock is released
on answer, or expires with the 20-second timer. The leaderboard is a sorted set: `ZADD` when a player joins,
`ZINCRBY` for every correct answer, `ZREVRANGE` to show it.

## Project structure

```
app/
  main.py          FastAPI app: routes, /healthz, /metrics
  config.py        settings from environment variables
  db.py            PostgreSQL pool, schema, queries
  schema.sql       tables
  rooms.py         rooms, non-overlapping questions, leaderboard (Redis)
  questions.py     checks for new questions, CSV and JSON upload
  seed_data.py     140 sample questions in four categories, easy to hard
  metrics.py       Prometheus counters and latencies
  static/          the web page (HTML, CSS, JavaScript)
tests/             30 unit and API tests (real PostgreSQL and Redis)
k8s/               Kubernetes manifests
infra/             Azure setup script and the Jenkins VM installer
Dockerfile         three stages: base, test, runtime
docker-compose.yml       app + PostgreSQL + Redis
docker-compose.test.yml  the tests, on top of the file above
Jenkinsfile        test, build, push, deploy
```

## Run it on your computer

```bash
cp .env.example .env          # then change the two values in .env
docker compose up --build
```

Open <http://localhost:8088>. To add questions, open **Add questions** and enter the `ADMIN_KEY` from `.env`.

## Run the tests

```bash
docker compose -f docker-compose.yml -f docker-compose.test.yml run --build --rm tests
docker compose -f docker-compose.yml -f docker-compose.test.yml down --volumes
```

## API

| Method and path | Purpose |
|---|---|
| `GET /api/categories` | Categories with their number of questions |
| `GET /api/questions?category=` | Questions, without answers |
| `POST /api/questions` | Add one question. Header `X-Admin-Key` |
| `POST /api/questions/upload` | Add many from a `.csv` or `.json` file. Header `X-Admin-Key` |
| `POST /api/rooms` | `{"category": "Mixed", "solo": false}`, returns the room code. `"solo": true` lets only the creator play. `"lobby": true` waits until a player starts the game, which needs at least two players. `"questions"` is 10 to 100 in steps of 5 |
| `POST /api/rooms/{code}/start` | Start a room that has a lobby. Header `X-Player-Token` |
| `POST /api/rooms/{code}/leave` | Leave the lobby before the start. Header `X-Player-Token` |
| `GET /api/rooms/{code}/qr.svg` | QR code of the invite link |
| `POST /api/rooms/{code}/join` | `{"name": "Ali"}`, returns a player token |
| `POST /api/rooms/{code}/next` | Next question, or the final score with a review of all answers. Header `X-Player-Token` |
| `POST /api/rooms/{code}/answer` | `{"question_id": 7, "choice": 2}`. Header `X-Player-Token` |
| `GET /api/rooms/{code}/leaderboard` | Scores, highest first |
| `GET /api/leaderboard?category=` | Best game of each player name |
| `GET /api/history` | Finished games from PostgreSQL |
| `DELETE /api/history` | Delete all finished games. Header `X-Admin-Key` |
| `GET /healthz` | 200 when PostgreSQL and Redis answer, otherwise 503 |
| `GET /metrics` | Prometheus metrics |

Interactive API documentation: `/docs`.

CSV upload format (answer is a letter):

```
category,topic,question,option_a,option_b,option_c,option_d,answer
DevOps,Docker,Which command lists running containers?,docker ps,docker run,docker rm,docker pull,A
```

## Deploy to Azure AKS

**1. Create everything.** In Azure Cloud Shell (or Git Bash after `az login`), in the project folder:

```bash
bash infra/azure-setup.sh <your public IP from https://ifconfig.me>
```

It creates the AKS cluster, the Jenkins VM, the firewall rules and the Kubernetes Secret with random values.
It writes the file `aks-kubeconfig` (the key to the cluster; Git ignores it). If Azure refuses the region or
VM size: `LOCATION=eastus AKS_NODE_SIZE=Standard_B2s_v2 bash infra/azure-setup.sh <ip>`.

**2. Docker Hub.** Create a public repository `quizarena` and an access token with Read & Write permission.

**3. Jenkins** at `http://<jenkins-ip>:8080`:

1. Unlock it with the first password (the script prints the command), choose **Install suggested
   plugins**, create your user. Install the plugins **GitHub** and **JUnit** if they are missing.
2. **Manage Jenkins > Credentials > Global**, add:
   - Username with password, ID `dockerhub`: your Docker Hub user and the token.
   - Secret file, ID `aks-kubeconfig`: the `aks-kubeconfig` file. Then delete the file from your computer.
3. **New Item** > Pipeline named `quizarena` > Pipeline script from SCM > Git > your repository,
   branch `*/main`, script path `Jenkinsfile`. Press **Build Now** once.

**4. GitHub webhook.** Repository **Settings > Webhooks**: `http://<jenkins-ip>:8080/github-webhook/`,
content type `application/json`, push events.

**5. Open the app.** `kubectl --kubeconfig aks-kubeconfig -n quizarena get service quizarena` shows the
`EXTERNAL-IP`. Open `http://<EXTERNAL-IP>`.

**Save credit:** `az aks stop -g quizarena-rg -n quizarena-aks` and
`az vm deallocate -g quizarena-rg -n jenkins-vm`. Start them again with `az aks start` and `az vm start`.
After the course: `az group delete -n quizarena-rg`.

## Live demo (3 minutes)

Before the demo: start the cluster and VM, open the app, Jenkins and a terminal. In the terminal:

```bash
export KUBECONFIG=/path/to/aks-kubeconfig     # or use Cloud Shell with az aks get-credentials
alias k='kubectl -n quizarena'
```

| Time | Do | Show and say |
|---|---|---|
| 0:00 | Start a room on your laptop, join it from your phone with the code | Two players never see the same question at once; the leaderboard updates live |
| 0:40 | In `app/static/index.html`, change the headline to "Quiz your friends: version 2", commit and push | The webhook starts Jenkins |
| 0:50 | Jenkins: Test, Build image, Push, Deploy | 41 tests on real PostgreSQL and Redis; a failure stops everything |
| 1:00 | `k get pods -w` | **Rolling update**: a new pod becomes ready before an old one stops |
| 1:40 | Reload the page | New headline; the footer shows the new version (build number and commit) |
| 1:50 | Load test, below | **HPA**: CPU goes up, pods go from 2 to up to 5 |
| 2:40 | `k rollout undo deployment/quizarena` | Back to the previous version in seconds |

Load test, in a second terminal:

```bash
k get hpa -w
```

```bash
k run load --image=busybox:1.37 --restart=Never -- /bin/sh -c \
  'for i in 1 2 3 4; do (while true; do wget -q -O- http://quizarena/api/categories >/dev/null; done) & done; wait'
```

Stop it with `k delete pod load`. One minute later the HPA goes back to 2 pods.

**Self-healing (extra):** `k delete pod -l app=quizarena`. New pods start at once. `k delete pod -l app=postgres`
shows that the questions are still there afterwards, because they are on the persistent disk.

## Security

- No password, token or key is in Git. Local values are in `.env`, cluster values in a Kubernetes Secret
  made by the setup script, Jenkins values in Jenkins Credentials.
- Adding questions needs the admin key. Playing needs the token given when joining.
- Containers run as normal users; the app has a read-only filesystem.
- SSH and Jenkins are reachable only from your IP address (and GitHub, for the webhook).
- Limits: no HTTPS yet, and the Jenkins key has full rights on the cluster.

## Assumptions

- Invite links and QR codes use the address in the browser. `localhost` opens only on your own computer, so for phones on
  the same Wi-Fi set `PUBLIC_URL=http://<your Wi-Fi address>:8088` in `.env`.
- Every quiz mixes easy, medium and hard questions in equal parts. Questions added by the admin count as medium.
- Players have no accounts: the leaderboard groups results by name.
- Rooms live in Redis for two hours. If Redis restarts, running games are lost; history and questions are not.
- 10 points per correct answer, 20 seconds per question (`QUESTION_SECONDS` in `k8s/configmap.yaml`).
- The creator chooses 10 to 100 questions, in steps of 5, but not more than the category holds. Up to 8 players per room, or 1 in a solo game. If every remaining question of a player is held by others, the player waits a moment.

# HarnessPracRepo: Dev → Prod promotion with Harness

A small FastAPI app that returns a random message, built once and promoted from a Dev Kubernetes cluster to a separate Prod cluster by a Harness pipeline that starts on every push to `main`.

```
git push (main)
   │  GitHub webhook
   ▼
Harness pipeline: random-message
   ├─ Build          tests → multi-arch image → ghcr.io/sriramkosaraju/random-message:<run number>
   ├─ Deploy Dev     kubectl apply → rollout status → smoke test (checks version) → rollback on failure
   ├─ Approve Prod   Harness approval (user group)
   └─ Deploy Prod    same image tag → rollout status → smoke test → rollback on failure
```

## What is in the repo

| Path | Purpose |
| --- | --- |
| `app/main.py` | FastAPI app: `GET /message` returns a random message plus `version` and `env`; `GET /healthz` for probes |
| `app/test_main.py` | Unit tests run in the Build stage |
| `Dockerfile` | Python 3.12 slim image, runs as a non-root user on port 8080 |
| `.harness/pipeline.yaml` | The Harness pipeline definition (v1 YAML) |

The `version` field is the Harness run number and `env` is `dev` or `prod`, so a single `curl` proves which build is running where.

## Environment

| Piece | Choice |
| --- | --- |
| Clusters | Two K3s clusters via k3d on one laptop: `k3d-dev` (ingress on :8081) and `k3d-prod` (ingress on :8082) |
| Delivery | Harness (free plan), project `HarnessPrac` |
| Delegates | One per cluster (`dev-delegate`, `prod-delegate`), outbound-only |
| Registry | GitHub Container Registry, private |
| Build | Harness Cloud; image built for `linux/amd64` and `linux/arm64` (the laptop's k3d nodes are ARM) |

Assumption: Dev and Prod are separate clusters with separate delegates and connectors, but they share one laptop. In production they would run on separate infrastructure and accounts.

## Run it yourself

```bash
# clusters
k3d cluster create dev  --api-port 6550 -p "8081:80@loadbalancer"
k3d cluster create prod --api-port 6551 -p "8082:80@loadbalancer"

# per cluster: namespace, image-pull secret, deploy permission
for ctx in k3d-dev k3d-prod; do
  kubectl --context $ctx create namespace random-message
  kubectl --context $ctx -n random-message create secret docker-registry ghcr-pull \
    --docker-server=ghcr.io --docker-username=<github-user> --docker-password=<token>
  kubectl --context $ctx -n random-message create rolebinding harness-deployer \
    --clusterrole=edit --serviceaccount=random-message:default
done
```

Then in Harness: install a delegate in each cluster (always with `--kube-context`), create the secret `github_pat` and the connectors `github`, `ghcr`, `dockerhub`, `k8s_dev`, `k8s_prod`, import `.harness/pipeline.yaml`, and add a GitHub push trigger.

Check the result:

```bash
curl -s localhost:8081/message   # {"message": "...", "version": "2", "env": "dev"}
curl -s localhost:8082/message   # {"message": "...", "version": "2", "env": "prod"}
```

## Moving parts and failure modes

| Component | Needs | What can fail | Effect |
| --- | --- | --- | --- |
| GitHub webhook | Webhook pointing at the Harness trigger | Not delivered, wrong URL | No run starts; running apps unaffected |
| Harness SaaS | Project, connectors, secrets | Outage, bad connector or secret | No builds or deploys; running apps unaffected |
| Build (Harness Cloud) | Credits, GHCR token | Tests fail, push denied | Pipeline stops before Dev, by design |
| GHCR | Lowercase image path, pull secret per cluster | Missing secret, wrong path | New pods cannot start; old pods keep serving |
| Delegates | Outbound HTTPS, valid token | Pod down, network blocked | Deploys to that cluster stop; the other cluster is unaffected |
| Clusters | Single k3d node each | Node or Docker down | That environment is down (single point of failure here) |
| Deploy step | kubectl image, namespace RoleBinding | Unhealthy pods, wrong version | Rollout undo; Prod is never reached from a failed Dev |
| Approval | A member of the approver group | Nobody approves | Prod stays on the previous build |

Delivery and runtime are separate paths: most delivery failures stop new deploys, not the running application.

## Problems hit during the build, and the fixes

- **Delegate installed into the wrong cluster.** The copied Helm command used the default release name `helm-delegate` and no kube context, so both installs went to the current context. Fixed with a release name per delegate and an explicit `--kube-context`.
- **Pipeline YAML rejected.** An AI-drafted pipeline used Harness's older YAML schema. Rebuilt in the v1 format, following the validator's messages.
- **Native Kubernetes deploy steps failed on ARM.** The step pod was rejected with empty container images. Pinning step versions, setting the platform and an image connector did not help, so the deploy runs as a containerised `kubectl` step with rollout status, a smoke test and automatic rollback.
- **Approval did not start.** The step accepts user groups, not individual users; approvers are a user group.
- **GitHub trigger did not start runs.** GitHub delivered the push (HTTP 200) but the trigger never matched it; the webhook was reconfigured so pushes reach this pipeline's trigger.
- **Image architecture.** Harness Cloud builds on AMD64 while k3d nodes are ARM, so the image is built for both.

## What is missing for production

- **Secrets:** tokens and the pull secret were created by hand. Use a vault with External Secrets, and OIDC or a GitHub App instead of personal access tokens.
- **Native Harness deploy steps** for release tracking, plus Continuous Verification against Prometheus and a canary for Prod.
- **Approvals:** separation of duties (the person who triggers cannot approve) and a ServiceNow change record.
- **Security scanning:** SAST and SCA, an image scan, an SBOM, and OPA policies such as "Prod needs approval" and "no `latest` tags".
- **Observability:** metrics, logs and alerts on SLOs (availability, p95 latency).
- **Infrastructure:** multi-node clusters in separate accounts, provisioned with Terraform from a pipeline; TLS, default-deny network policies, namespace-scoped delegate RBAC and 2+ delegate replicas.
- **GitOps:** Argo CD so cluster state always matches Git.

## How AI was used

Claude drafted the app, tests, Dockerfile and pipeline YAML; the Harness AI panel was used to analyse failed runs. Everything touching credentials, networking or Prod was checked by hand. AI output was wrong several times (an outdated YAML schema, a Prod step pointing at the rollback template, a stale connector status) and was corrected using the validator, live connector tests and pipeline logs.

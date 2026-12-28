# Agent access and recovery

This is a design and disposable-host runbook for [Phase 1](https://github.com/KarlSchoch/missour.ai/issues/50). Live configuration needs separate authorization.

## Parity inventory (#56)

| Area | Repository evidence | Development target and checks still needed |
| --- | --- | --- |
| Host | server-setup.sh targets Ubuntu with Docker Engine, Compose v2, Netdata and optional UFW | Separate VM. Confirm live OS, CPU, RAM, disk headroom, region, daemon and Compose versions with an authorized operator before sizing. |
| Ingress | docker-compose.yml and nginx/default.conf expose 80/443, proxy to web on 8000 and restrict Netdata. Certbot manages TLS. | Independently authenticated development ingress, separate DNS and certificates. Verify cloud firewall, host rules and recovery path before changes. |
| Runtime | Dockerfile builds with Node 20, Python 3.12, Deno and FFmpeg. Web uses Uvicorn. Celery uses two processes and RabbitMQ 3 with a persistent volume. | Match production image versions and private broker networking. Confirm deployed digests, concurrency, queue latency and memory peaks. The offline runner uses Node 22 for browser tests and has no real broker. |
| Data | Web and worker share SQLite and media mounts. Environment files supply application, provider and broker configuration. | Synthetic database, isolated media, separate broker credentials, dummy providers. Never copy production volumes or environment files. Verify storage capacity and reset safety. |
| Operations | Separate web, worker, proxy and certificate logs. Netdata uses host port 19999. | Keep raw logs private. Phase 2 adds filtered tracing. Confirm live retention, rotation and monitoring permissions without reading personal data. |
| Test budget | Development test container uses one CPU, 1536 MiB, 256 processes and a 15 minute host timeout. | Allow additional headroom for Docker builds, browser and running stack. Measure before committing spend. Provider reachability may differ by public IP. |

The inventory reflects source, not an inspection of a live server. For parity acceptance in 1B/1C, send a synthetic WAV through authenticated HTTPS, observe one RabbitMQ delivery and worker completion, verify the fixture result and a single billing disposition after retry, then reset. Include a blocked YouTube fixture, a worker restart and a representative large upload. Record release, timings, peak memory and skips. Offline tests alone cannot prove that path.

## Authorization matrix (#57)

| Principal | Credential holder and permitted operations | Denials and recovery owner |
| --- | --- | --- |
| Human administrator | Operator outside the agent session. Console, provisioning and emergency access. | Never forward personal keys. Human retains a separate recovery path and revokes role keys. |
| Development | Isolated client with development Ed25519 key. Stream a snapshot to a fixed offline test suite on a dedicated development host. | No host shell, direct Docker, production credentials or production routing. Administrator removes the key and development sudo policy. |
| Production diagnostics | Isolated client with a separate diagnostic key. Fixed status and bounded metadata probe only. | No sudo grants, arbitrary downloads, raw logs, test source, deployment or database access. Administrator revokes the key. |
| Future deployment | Independently approved pipeline identity for a reviewed digest. No credentials provisioned here. | No self-approval or agent access to production secrets. Human release owner disables trust. |

- **Normal test** ? The development key streams the snapshot over stdin. Extraction happens only inside the disposable container. Development changes do not authorize deployment.
- **Incident** ? Use production status and, if authorized, a fixed public video ID. Record only sanitized results. Reproduce in development. Escalate requests for unavailable evidence to a human until Phase 2.
- **Compromise** ? From the recovery console revoke the affected identity, drain active sessions and jobs, review access records and replace keys. Revoke both if the shared client was compromised. Rotate any exposed application credentials separately.

An SSH alias cannot isolate other readable credentials. Use a dedicated non-admin OS session or VM with no personal home mounts, inherited SSH agent, cloud credentials, GitHub CLI keyring, privileged groups, Docker socket or administrator tokens. Separate clients further if the workload must not hold both role keys. A personal GitHub login or a workflow writer can undermine separation. Review #83 before giving workflows any deployment trust. Keep the administrator-controlled provisioning checkout separate from development uploads.

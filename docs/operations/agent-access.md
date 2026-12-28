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

## Rehearse without any live accounts (#58-60)

From the repository root with Docker and Bash, run `bash scripts/test-agent-access.sh`. It builds a minimal Ubuntu 24.04 image from selected source and cached packages, then runs three disposable fixtures without external networking, published ports or a Docker socket. The build downloads packages. Each run creates synthetic keys and a fresh local sshd. Test suites use a Docker CLI double to verify stdin and exit codes. The YouTube worker is replaced with an argument check. There is no systemd service manager inside these fixtures.

Expect PASS for development, production and production legacy. The tests verify independent aliases, host key rejection, agent socket separation, denial of forwarding and shell requests, rotation, revocation and continued fixture administrator login. An administrator must still verify real host policies, groups, existing sessions, firewall and recovery before approving live use.

## Operator runbook for a future authorized installation

1. Keep an independent administrative session open and verify console recovery. Use separate machines and confirm the intended target from inventory. Verify that no global SSH, group, sudo or directory policy grants alternate access to the reserved accounts. Check the reviewed checkout and the existing server configuration before running as root.
2. Obtain each server's Ed25519 host **public** key from a trusted administrative console. Compare its SHA256 fingerprint independently with `ssh-keygen -lf FILE`. Never accept an unverified network scan as proof. Use a separate unprivileged Linux VM or OS account for the agent. Do not run the client setup as the laptop administrator. Ensure its home is outside any repository.
3. In that isolated client, run the following with the verified public files. This generates two unattended keys under a private directory with mode 0600 on private files. Use an encrypted, disposable home and restrict access to the session. It intentionally ignores ambient SSH agents and normal user config. Reruns preserve keys. A changed pin fails until the operator re-verifies both keys and replaces the dedicated known_hosts file.

```bash
bash scripts/setup-agent-client.sh DEV_HOST dev-host.pub PROD_HOST prod-host.pub
ssh-keygen -lf ~/.ssh/missourai/development.pub
ssh-keygen -lf ~/.ssh/missourai/production.pub
```

4. Confirm distinct fingerprints. Transfer only the corresponding agent **public** file to each operator via a trusted channel. On each verified Ubuntu host run exactly one command from a trusted checkout as root. Use the matching role and public file. The first successful role selection pins the host in `/etc/missourai-agent-role`. Never change the pin to repurpose a live host. Development requires Docker Engine at /usr/bin/docker. Both require OpenSSH and Python 3. Initial builds and package installation need network access.

```bash
# Development host only
AGENT_ROLE=development AGENT_ACCESS=enabled AGENT_PUBLIC_KEY="$(cat /root/development.pub)" bash server-setup.sh --agent-only

# Production host only
AGENT_ROLE=production AGENT_ACCESS=enabled AGENT_PUBLIC_KEY="$(cat /root/production.pub)" bash server-setup.sh --agent-only
```

5. Verify the original administrator can still connect from another session. From the isolated client use the explicit config. Development accepts only test django, frontend, billing and ui. Review the source first. The client sends current tracked frontend, Django and fixture files plus selected scripts and manifests, including unstaged changes. Stage new files or use git add -N. The host does not extract the archive. UI ignores screenshot baselines. Billing uses a fixture broker. Test commands execute arbitrary uploaded code inside a non-root container on the development kernel.

```bash
python3 scripts/remote-test.py django --label transcription.tests.test_youtube
ssh -F ~/.ssh/missourai/config missour-prod-diagnostics status
# Requires explicit authorization for a live request and a public 11-character video ID
ssh -F ~/.ssh/missourai/config missour-prod-diagnostics youtube VIDEO_ID
```

6. Verify each role rejects the other role's operations and interactive login. Production status reports uptime, root disk and Docker/Netdata state. The metadata probe checks only the administrator-installed worker with a timeout and one concurrent extraction. It cannot establish full provider, caption or billing functionality.

## Rotation, downgrade and revocation

The earlier combined account from branch agent-server-loging is reserved for production diagnostics. A checkout or ordinary base setup does **not** revoke existing access. For an upgrade first disable the old identity with the production revocation command below. Drain existing sessions and any old jobs. Confirm the old sudo policy and helper are gone. Use a new dedicated key, then enable production as above. The explicit production installer also removes the legacy helper, project and sudo policy on a valid upgrade. Legacy DIAGNOSTICS_* arguments are rejected. Old runner images are not automatically deleted. Never use the earlier combined script as rollback.

For rotation, prepare a fresh pair in the isolated home with `ssh-keygen -t ed25519`, confirm fingerprints, install the new public key on the matching host and replace that client's corresponding key pair. Verify that the previous key fails and the new key works. A malformed replacement leaves the existing authorization intact. For emergency revocation run the matching command on the affected host as root.

```bash
AGENT_ROLE=development AGENT_ACCESS=disabled bash server-setup.sh --agent-only
AGENT_ROLE=production AGENT_ACCESS=disabled bash server-setup.sh --agent-only
```

Revocation removes the managed key and helper policy, preserving the locked account, role marker and dependencies. Separately end existing sessions and test jobs after identifying them. Verify refusal of new logins and a working operator login. If setup fails, keep access disabled and investigate using the console. Do not relax host verification or grant the agent admin rights to recover.

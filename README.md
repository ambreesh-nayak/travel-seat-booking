# Travel Seat Booking

Reserve synthetic route seats without payment or passenger records.

## Architecture

**React browser UI → Python API → PostgreSQL.** A small web gateway serves React and proxies only the documented API paths. Only the gateway publishes a port, bound to loopback. The app database credential is scoped to the lab database and the API serializes short writes so validation and history updates remain atomic across API replicas.

This is a local portfolio lab, not a hosted app. Use synthetic entries only. It has no authenticated user accounts or payment or remote integrations. Do not publish the app endpoint publicly. A cloud test needs managed PostgreSQL with TLS and proper authentication at the edge.

## Run and verify

Requires Docker with Compose v2, Python 3.12+, and OpenSSL. From the repository root:

```sh
sh scripts/start.sh
# Open http://127.0.0.1:8080/
python3 compose_check.py
docker compose down
```

Use a fresh disposable database for the smoke script. Compose generates local credentials in ignored `.env`; don't commit them. Keep `.env` with the volume; changing it does not rotate a pre-existing database. Explicitly use `docker compose down --volumes` only to wipe demo data.

For a fast API/policy test without Docker or third-party libraries, run `python3 -m unittest -v`. It uses SQLite for local testing. The Compose test is the end-to-end PostgreSQL check. CI uses read-only repository permissions, a pinned checkout action and no cloud credentials; it does not deploy.

## Demo

Create R-17 with 12 seats, book three, and try to reserve 99. The seat pool never goes below zero, and cancellation requires the exact original reservation. Payloads contain references only, never passenger names.

```sh
curl -fsS http://127.0.0.1:8080/api/records -H 'Content-Type: application/json' -d '{"route":"R-17 city shuttle","capacity":12}'
# On a fresh volume the ID is 1. Use the returned ID on nonempty setups.
curl -fsS http://127.0.0.1:8080/api/records/1/action -H 'Content-Type: application/json' -d '{"mode":"reserve","seats":3,"reference":"DEMO-17"}'
curl -fsS http://127.0.0.1:8080/api/records/1/history
```

Rejected actions do not add revisions. The revision reader does not guarantee tamper resistance. Limits are 250 records, 50 revisions each, and 4 KiB per request. Replica counts are configuration, not a measured throughput or availability claim.

## Cloud architecture and DevSecOps

[Portable Kubernetes profile and architecture](deploy/KUBERNETES.md) · [Security controls and limitations](SECURITY.md) · [Argo CD GitOps](deploy/gitops/)

The opt-in Helm profile configures **54–108 application pods** across web and API. A shared PostgreSQL service is outside the chart. These are configured limits, not measured throughput; managed database and cloud rollout are not verified. The default profile is intentionally small and private.

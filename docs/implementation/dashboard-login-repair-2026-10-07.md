# Dashboard login API configuration repair

7 October 2026. The founder reported generic “Login failed” on the CRM.
The account was active/unlocked and the supplied password matched the stored
hash. Direct authentication at the actual API succeeded with the expected cookie
and CORS headers. No password, account role or authentication policy was changed.

The deployed dashboard's active App bundle had been compiled with
`https://api.carboncraft.in/api/admin`, an unreachable retired address. Browser
refresh/login requests targeted that host and aborted. The correct deployment
configuration is `https://api-dashboard.carboncraft.in/admin`. A healthy nginx
container and mocked frontend checks did not verify the baked-in API address.

The dashboard was explicitly rebuilt with that production endpoint and overlaid
on its current immutable image, retaining existing assets and features. Its Docker
build default and production dotenv example now name the correct endpoint.
Vite emits public `build-config.json` containing only API URL and environment;
no credential/token is included. `scripts/check-release-dashboard.py IMAGE`
compares that actual immutable artifact with Compose's configured build argument,
then probes the real unauthenticated `/auth/me` contract and cookie-capable CORS.
Run it before and after every dashboard cutover. The negative artifact using the
retired address is rejected before activation.

Immutable dashboard release:
`sha256:fba52e8267a05d85130c8b11e384d3cacec6e17cee3ba752997f643c8a34f490`.
Production TypeScript/Vite build and 18 build-configuration checks passed.
The exact candidate was served under the real dashboard browser origin while
calling the real API: login HTTP 200, authenticated admin `/auth/me` HTTP 200,
secure HTTP-only cookie, successful refresh after reload and no browser errors.
The same checks passed through the actual public dashboard after deployment.

Cutover used the shared release lock, current dashboard base and exact existing
runtime environment. API configuration checks passed before/after recreation;
all 23 newly built file hashes match and the dashboard is healthy. Backend,
queue and scheduler images remain on the verified air-only pickup release, and
Mira host workers remain active. No API/queue/schema/Caddy change was required.
Private probes, manifests and rollback configuration remain under
`output/dashboard-login-repair-20261007/`, outside Git. Fresh page loading gets
new fingerprinted entry/App bundles; previous retained assets permit existing
tabs to finish loading until their next reload.

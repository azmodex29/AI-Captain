# AI Captain 5.5.2 — public deployment guide

This deployment preparation keeps the 5.5.2 routing implementation and its data files. It adds only deployment configuration: a backend Dockerfile, configurable CORS origins, and a frontend API base URL.

## Important limits

- The backend requires `backend/data/land_union.geojson`. This file is included in this repository and explicitly unignored in `.gitignore`.
- `backend/data/port_approaches.geojson` and `verified_waterways.geojson` are included as supplied. Do not invent or add chart approach records. Some WPI ports can therefore correctly be rejected when no verified approach exists.
- SeaRoute plus Natural Earth screening is a planning visualization, not chart-grade navigation.
- The API is public in this setup. CORS restricts browser origins but is not authentication or abuse protection. Add rate limiting/authentication before promoting it for unrestricted public use.
- Cloud Run may require a billing account even when usage remains within free allowances. Set budget alerts and a maximum instance count. Free quotas and prices depend on region and can change.

## Backend: Google Cloud Run

1. Create a Google Cloud project and enable billing, Cloud Run, and Artifact Registry.
2. Connect the public GitHub repository or build from the repository root using the included `Dockerfile`.
3. Deploy the container as a Cloud Run service. Use a region near expected users.
4. Set container port to `8080`, request timeout to 900 seconds for initial testing, and maximum instances to 1 initially to limit surprise usage. Start with 2 vCPU and 4 GiB RAM if the selected region/account permits; this may not be fully covered by free usage.
5. Set environment variable `CORS_ORIGINS` to the exact Cloudflare Pages origin, e.g. `https://ai-captain.pages.dev` (no trailing slash). Add a custom domain origin too if one is configured.
6. Do not set piracy-feed credentials unless you have a legitimate feed and permission to use it. Keep all credentials in backend service environment/secrets, never in Vite variables.
7. After deployment, test `https://YOUR-CLOUD-RUN-URL/api/health` and `https://YOUR-CLOUD-RUN-URL/api/routing/network-status`.

## Frontend: Cloudflare Pages

1. Import the same GitHub repository into Cloudflare Pages.
2. Framework preset: Vite; build command: `npm run build`; output directory: `dist`; root directory: `/`.
3. Add build environment variable `VITE_API_BASE_URL=https://YOUR-CLOUD-RUN-URL` (no trailing slash).
4. Deploy, then set the resulting `https://...pages.dev` origin in the backend `CORS_ORIGINS` variable and redeploy/restart the backend.
5. Test port search, route calculation, map/globe transitions, weather, and piracy layer empty/unconfigured state.

## Local development

Leave `VITE_API_BASE_URL` unset locally; Vite continues to proxy `/api` to `http://127.0.0.1:8000`.

## Public GitHub hygiene

Before the first push, inspect `git status` and search for secrets. Do not commit `.env`, API keys, cloud service-account JSON, private keys, virtual environments, or `node_modules`. The public repository exposes all committed source and data.

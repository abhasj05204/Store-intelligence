# Development dashboard

The Next.js dashboard connects to the central API and uses real data. Set
CENTRAL_API_ORIGIN to the authorized central API origin (default loopback
port 8001). Run `npm ci` and `npm run dev` from apps/web. The token prompt
is deliberately a development-only bridge for an externally issued API
access token. It is not a production login. Tokens remain in component
memory and are sent to the configured same-origin API proxy.

Select an authorized organization, select a store, load a UTC date range,
register cameras and import POS CSV if your role permits it. The API remains
the authority for access checks. No simulated data is substituted.
Production OIDC redirect/session flow, richer visualizations, calibration,
video uploads, store-specific roles, accessibility and E2E validation
remain open.

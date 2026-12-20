/*
Input: Every request to plovane.com and www.plovane.com
Output: The landing page files, the reset-password page for /reset-password/<token>,
  or the backend's answer for /api/...
Processing: Requests under /api/ are passed to the backend at API_ORIGIN (set in
  wrangler.jsonc), so the website calls its own address and needs no CORS. Everything
  else is served from frontend/landing as before. Without API_ORIGIN, /api/ answers 503.
Changed by: Claude Code
Date: 2026-12-20
*/
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    // Reset links look like /reset-password/<token>: serve the one reset page for all of them.
    if (/^\/reset-password\/[^/]+\/?$/.test(url.pathname) && !url.pathname.endsWith('index.html')) {
      return env.ASSETS.fetch(new Request(new URL('/reset-password/', url), request));
    }
    if (!url.pathname.startsWith('/api/')) return env.ASSETS.fetch(request);

    if (!env.API_ORIGIN) {
      return Response.json({ message: 'The Plovane API is not available yet.' }, { status: 503 });
    }
    const target = new URL(url.pathname + url.search, env.API_ORIGIN);
    const forwarded = new Request(target, request);   // same method, headers and body
    forwarded.headers.set('X-Forwarded-Host', url.host);
    forwarded.headers.set('X-Forwarded-Proto', 'https');
    return fetch(forwarded, { redirect: 'manual' });
  },
};

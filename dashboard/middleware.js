// Password gate for the whole site (pages AND data). Runs on Vercel before anything is served.
// The password lives only in Vercel's settings (DASHBOARD_PASSWORD) — never in this code.
// If it isn't set, nobody gets in (fails closed).
export const config = { matcher: "/(.*)" };

function same(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

export default function middleware(request) {
  const pw = process.env.DASHBOARD_PASSWORD || "";
  const auth = request.headers.get("authorization") || "";
  if (pw && auth.startsWith("Basic ")) {
    try {
      const decoded = atob(auth.slice(6));
      const pass = decoded.slice(decoded.indexOf(":") + 1);
      if (same(pass, pw)) return; // let the request through
    } catch (e) { /* fall through to 401 */ }
  }
  return new Response("Private dashboard — sign in.", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="Job dashboard", charset="UTF-8"', "Cache-Control": "no-store",
               "X-Robots-Tag": "noindex, nofollow" },
  });
}

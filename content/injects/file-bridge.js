const prefix = "/__lazycat_file_bridge/";
const appHost = String(ctx.params.appDomain).toLowerCase();
const boxHost = String(ctx.params.boxDomain).toLowerCase();
const requestHost = String(ctx.request.host).toLowerCase();
const origin = ctx.headers.get("Origin");

// The official chooser reads with fetch and uploads with XMLHttpRequest.
// Prevent a document or script from being loaded from the drive under LandPPT's origin.
if (!ctx.safe_uid || requestHost !== appHost || !appHost.endsWith("." + boxHost) ||
    (origin && origin !== "https://" + appHost) ||
    ctx.headers.get("Sec-Fetch-Site") !== "same-origin" ||
    ctx.headers.get("Sec-Fetch-Dest") !== "empty") {
  ctx.response.send(403, "Invalid file bridge origin");
  return;
}
if (!["GET", "HEAD", "PUT"].includes(ctx.request.method)) {
  ctx.response.send(405, "Unsupported file operation");
  return;
}
const path = String(ctx.request.path);
const relative = path.slice(prefix.length);
if (!path.startsWith(prefix) || !relative) {
  ctx.response.send(400, "Invalid file path");
  return;
}
try {
  const decoded = decodeURIComponent(relative);
  if (/[\\\x00-\x1f]/.test(decoded) || decoded.split("/").some(part => part === "." || part === "..")) {
    ctx.response.send(400, "Invalid file path");
    return;
  }
} catch {
  ctx.response.send(400, "Invalid file path encoding");
  return;
}

ctx.headers.del("Origin");
ctx.headers.del("Referer");
ctx.headers.del("Authorization");
// Files needs the platform session. Keep LandPPT's native login cookie on its origin.
const cookies = (ctx.headers.get("Cookie") || "").split(";").map(part => part.trim())
  .filter(part => part && !part.startsWith("session_id="));
if (cookies.length) ctx.headers.set("Cookie", cookies.join("; "));
else ctx.headers.del("Cookie");
ctx.proxy.to("https://file." + boxHost, {
  path: "/files/home/" + relative,
  query: ctx.request.raw_query,
  use_target_host: true,
  timeout_ms: 120000,
  on_fail: "error",
});

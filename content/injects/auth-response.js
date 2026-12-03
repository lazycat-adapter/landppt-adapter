const { method, path } = ctx.request;
if (!ctx.safe_uid || method !== 'POST') return;
try {
  const pending = ctx.flow.get('landppt.candidate');
  if (!pending || pending.uid !== ctx.safe_uid || pending.path !== path) return;
  const key = 'landppt.login.v1';
  const current = ctx.persist.get(key);
  // A delayed response must not overwrite a newer account or password.
  if (current?.username !== pending.previous?.username || current?.password !== pending.previous?.password) return;
  if (path === '/auth/login') {
    if (ctx.status !== 302 || ctx.headers.get('Location') !== '/dashboard' ||
        !ctx.headers.getValues('Set-Cookie').some(v => /^session_id=[\w-]+(?:;|$)/.test(v))) return;
  } else if (path === '/auth/change-password') {
    if (!current || ctx.status !== 200 || !/^text\/html\b/i.test(ctx.headers.get('Content-Type') || '')) return;
    // The native success and validation-error pages both use status 200.
    const html = ctx.body.getText({ max_bytes: 262144 });
    const json = /<script id="antdData" type="application\/json">([\s\S]*?)<\/script>/.exec(html);
    if (!json) return;
    const data = JSON.parse(json[1]);
    if (data.page !== 'profile' || data.error || data.success !== '密码修改成功' || !data.profile?.username) return;
    if (data.profile.username !== current.username &&
        data.profile.email?.toLowerCase() !== current.username.toLowerCase()) return;
  } else return;
  ctx.persist.set(key, { username: pending.username, password: pending.password });
} catch { /* Do not change LandPPT's response if persistence is unavailable. */ }

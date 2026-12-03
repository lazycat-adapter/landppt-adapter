// LandPPT's native HTML forms post urlencoded data. LazyCat keeps flow local
// to this request and scopes persist to the authenticated device user.
const { method, path, host } = ctx.request;
if (!ctx.safe_uid || method !== 'POST' || !['/auth/login', '/auth/change-password'].includes(path)) return;
const site = ctx.headers.get('Sec-Fetch-Site');
if (ctx.headers.get('Origin') !== 'https://' + host || (site && site !== 'same-origin')) return;
if (!/^application\/x-www-form-urlencoded(?:;|$)/i.test(ctx.headers.get('Content-Type') || '')) return;

try {
  const form = ctx.body.getForm({ max_bytes: 65536 });
  const field = name => Array.isArray(form[name]) && form[name].length === 1 ? form[name][0] : null;
  const previous = ctx.persist.get('landppt.login.v1');
  let username, password;
  if (path === '/auth/login') {
    username = field('username')?.trim();
    password = field('password');
  } else {
    if (!previous?.password || previous.password !== field('current_password')) return;
    username = previous.username;
    password = field('new_password');
    if (password !== field('confirm_password')) return;
  }
  if (!username || !password) return;
  ctx.flow.set('landppt.candidate', { uid: ctx.safe_uid, path, previous: previous || null, username, password });
} catch { /* A storage or parsing error leaves the native request intact. */ }

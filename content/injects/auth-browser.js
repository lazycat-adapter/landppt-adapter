// Run only in the top-level, authenticated LandPPT page. The password stays
// in user-scoped LazyCat storage until the matching native form is visible.
const path = location.pathname;
const onPage = () => ctx.safe_uid && window.isSecureContext && window.self === window.top &&
  location.host === ctx.request.host && location.pathname === path;
if (!onPage() || !['/auth/login', '/auth/profile'].includes(path)) return;

const setValue = (input, value) => {
  // Use the DOM setter so React's controlled profile field also observes the change.
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
};

function loginControls() {
  const query = new URLSearchParams(location.search);
  if (!onPage() || query.has('success') || query.has('error') || query.get('tab') === 'register') return;
  const form = document.querySelector('#panel-login.is-active form#loginFormElement');
  if (!form || form.method !== 'post' || form.action !== location.origin + '/auth/login' ||
      document.querySelector('#panel-login .alert--danger')) return;
  const username = form.querySelector('#username[name="username"][autocomplete="username"]');
  const password = form.querySelector('#password[name="password"][type="password"][autocomplete="current-password"]');
  const button = form.querySelector('#loginBtn[type="submit"]');
  if (username && password && button && !button.disabled && !button.hasAttribute('formaction')) {
    return { form, username, password, button };
  }
}

async function login() {
  const fields = loginControls();
  if (!fields || fields.form.dataset.lzcLoginAttempt || fields.username.value || fields.password.value) return;
  fields.form.dataset.lzcLoginAttempt = '1';
  const saved = await ctx.persist.get('landppt.login.v1');
  if (!saved?.username || !saved.password || loginControls()?.form !== fields.form ||
      fields.username.value || fields.password.value) return;
  setValue(fields.username, saved.username);
  setValue(fields.password, saved.password);
  fields.form.requestSubmit(fields.button);
}

function profileField() {
  if (!onPage()) return;
  const data = JSON.parse(document.querySelector('#antdData')?.textContent || '{}');
  if (data.page !== 'profile' || !data.profile?.username) return;
  const input = document.querySelector('form.account-password-form input[type="password"][autocomplete="current-password"]');
  if (input) return { input, profile: data.profile };
}

function watchProfile() {
  let pending = false;
  const observer = new MutationObserver(update);
  function stop() {
    observer.disconnect();
    window.removeEventListener('pagehide', stop);
  }
  async function update() {
    if (pending) return;
    try {
      const field = profileField();
      if (!field) return;
      stop();
      if (field.input.value) return;
      pending = true;
      const saved = await ctx.persist.get('landppt.login.v1');
      const active = profileField();
      if (!active || active.input !== field.input || active.input.value || !saved?.username || !saved.password) return;
      if (active.profile.username === saved.username ||
          active.profile.email?.toLowerCase() === saved.username.toLowerCase()) setValue(active.input, saved.password);
    } catch { stop(); }
  }
  observer.observe(document.documentElement, { subtree: true, childList: true });
  window.addEventListener('pagehide', stop, { once: true });
  void update();
}

function start() {
  if (path === '/auth/login') void login().catch(() => {});
  else watchProfile();
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
else start();

import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync } from 'node:fs';
import { rm } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

const chrome = process.env.CHROME_BIN || ['/usr/bin/chromium', '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable'].find(existsSync);
const options = { skip: !chrome && 'Set CHROME_BIN to run the browser tests.' };
const exportPath = '/api/landppt/tasks/demo-task/download';

async function browser(t, file, path, scenario) {
  const profile = mkdtempSync(join(tmpdir(), 'landppt-inject-'));
  const script = readFileSync(new URL('../content/injects/' + file, import.meta.url), 'utf8');
  const puts = [];
  let downloads = 0;
  let report;
  const reported = new Promise(resolve => { report = resolve; });
  const server = createServer(async (req, res) => {
    if (req.method === 'POST' && req.url === '/__test_done') {
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      res.writeHead(204); res.end();
      report(Buffer.concat(chunks).toString());
      return;
    }
    if (req.url === '/inject.js') {
      res.setHeader('Content-Type', 'text/javascript');
      return res.end('window.inject = async function(ctx) {\n' + script + '\n}');
    }
    if (req.url === exportPath) {
      downloads++;
      res.setHeader('Content-Type', 'application/pdf');
      res.setHeader('Content-Disposition', "attachment; filename*=UTF-8''%E8%AE%A1%E5%88%92.pdf");
      return res.end('PDF bytes');
    }
    if (req.url.startsWith('/__lazycat_file_bridge/')) {
      if (req.method === 'GET') return res.end('input bytes');
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      puts.push([req.url, req.headers.owner, req.headers['if-none-match'], Buffer.concat(chunks).toString()]);
      res.writeHead(201); return res.end();
    }
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    res.end(`<!DOCTYPE html><main></main><script src="/inject.js"></script><script>
      const pause = () => new Promise(r => setTimeout(r, 30));
      const check = (x, why) => { if (!x) throw Error(why); };
      const ctx = { safe_uid: 'member', request: { host: location.host }, params: { locale: 'en' } };
      const finish = body => fetch('/__test_done', { method: 'POST', body });
      addEventListener('error', e => finish('Page error: ' + e.message));
      addEventListener('unhandledrejection', e => finish('Unhandled rejection: ' + e.reason));
      (async () => { ${scenario} })().then(() => finish('pass'), e => finish(e.stack || String(e)));
    </script>`);
  });
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  t.after(async () => {
    await new Promise(resolve => {
      server.close(resolve);
      server.closeAllConnections();
    });
    await rm(profile, { recursive: true, force: true, maxRetries: 8, retryDelay: 150 });
  });
  const url = 'http://127.0.0.1:' + server.address().port + path;
  const child = spawn(chrome, [
    '--headless', '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage', '--disable-background-networking',
    '--user-data-dir=' + profile, url,
  ], { stdio: ['ignore', 'ignore', 'pipe'] });
  // Chrome helpers inherit stderr. Its close event also waits for them to finish.
  child.stderr.resume();
  const closed = new Promise(resolve => child.once('close', (code, signal) => resolve(signal || code)));
  let timer;
  try {
    const result = await Promise.race([
      reported,
      closed.then(reason => { throw Error('Chrome exited before reporting the result: ' + reason); }),
      new Promise((_, reject) => child.once('error', reject)),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(Error('Browser scenario timed out: ' + file)), 30000);
      }),
    ]);
    assert.equal(result, 'pass');
  } finally {
    clearTimeout(timer);
    child.kill('SIGTERM');
    const forceExit = setTimeout(() => child.kill('SIGKILL'), 2000);
    await closed;
    clearTimeout(forceExit);
  }
  return { downloads, puts };
}

test('native login submits once, honors account switching, and fills only the active profile’s current password', options, async t => {
  await browser(t, 'auth-browser.js', '/auth/login', `
    const main = document.querySelector('main');
    const form = '<div id="panel-login" class="panel is-active"><form method="post" action="/auth/login" id="loginFormElement"><input name="username" id="username" autocomplete="username"><input type="password" name="password" id="password" autocomplete="current-password"><button type="submit" id="loginBtn">Login</button></form></div>';
    const saved = { username: 'a@example.org', password: 'test-only' };
    let reads = 0, submits = 0;
    ctx.persist = { async get() { reads++; return saved; } };
    document.addEventListener('submit', e => { e.preventDefault(); submits++; });
    main.innerHTML = form;
    const route = path => history.replaceState(null, '', path);
    route('/share/example'); await inject(ctx); await pause();
    check(reads === 0 && !username.value && !password.value, 'read a credential on shared slides');
    route('/auth/login?tab=register'); await inject(ctx); await pause();
    check(reads === 0, 'read on registration');
    route('/auth/login'); loginFormElement.action = 'https://other.example/auth/login';
    await inject(ctx); await pause(); check(reads === 0, 'read on wrong form origin');
    loginFormElement.action = '/auth/login'; await inject(ctx); await pause(); await inject(ctx); await pause();
    check(submits === 1 && username.value === saved.username && password.value === saved.password, 'native login did not submit exactly once');
    main.innerHTML = form; route('/auth/login?success=logged-out');
    await inject(ctx); await pause(); check(submits === 1, 'immediately signed back in on logout');
    route('/auth/profile');
    main.innerHTML = '<form class="account-password-form"><input id="current_password" type="password" autocomplete="current-password"><input type="password" autocomplete="new-password"></form>';
    const data = document.createElement('script'); data.type = 'application/json'; data.id = 'antdData'; document.body.append(data);
    data.textContent = JSON.stringify({ page:'profile', profile: {username:'someone',email:'s@example.org'} });
    await inject(ctx); await pause(); check(!current_password.value, 'filled another native account');
    data.textContent = JSON.stringify({ page:'profile', profile: {username:'alice',email:'a@example.org'} });
    await inject(ctx); await pause();
    check(current_password.value === saved.password && !main.querySelector('[autocomplete=new-password]').value && submits === 1, 'incorrect profile fill');
  `);
});

test('imports cloud bytes into the native upload input and saves real editor task downloads with their native filename', options, async t => {
  const result = await browser(t, 'lzc-file-chooser-inject.js', '/projects/one/slides-editor', `
    customElements.define('lzc-file-picker', class extends HTMLElement {});
    let directClicks = 0; let localFile;
    HTMLAnchorElement.prototype.click = function() {
      directClicks++;
      if (this.href.startsWith('blob:')) localFile = fetch(this.href).then(r => r.text());
    };
    await inject(ctx);
    const chooser = () => Array.from(document.documentElement.children).map(e => e.shadowRoot?.querySelector('lzc-file-picker')).find(Boolean);
    async function waitFor(read, message) {
      const deadline = Date.now() + 10000;
      for (;;) {
        const value = read();
        if (value) return value;
        check(Date.now() < deadline, message);
        await pause();
      }
    }
    const waitPicker = () => waitFor(chooser, 'chooser did not open');
    function choose(picker, entry) { picker.dispatchEvent(new CustomEvent('submit', { detail: [[entry], 'files'] })); }
    const open = window.showOpenFilePicker();
    let picker = await waitPicker();
    choose(picker, { filename:'/notes.md', webdavUrl:'https://file.box.heiyu.space/files/home/notes.md' });
    const [handle] = await open;
    check(handle.__lazyCatWebdavUrl === '/__lazycat_file_bridge/notes.md', 'opened file handle lost its URL');
    const input = document.createElement('input'); input.type='file'; input.accept='.md'; document.body.append(input);
    input.click(); let p = await waitPicker();
    check(p.extname === 'md', 'import filter lost');
    const changed = new Promise(resolve => input.addEventListener('change', resolve, { once: true }));
    choose(p, { basename:'notes.md', filename:'/notes.md', webdavUrl:'https://file.box.heiyu.space/files/home/notes.md', owner:'other' });
    await changed; check(await input.files[0].text() === 'input bytes' && input.files[0].name === 'notes.md', 'upload bytes lost');
    const anchor = document.createElement('a'); anchor.href='/api/landppt/tasks/demo-task/download'; anchor.download=''; anchor.click();
    p = await waitPicker(); check(p.saveNames[0] === '计划.pdf', 'lost RFC 5987 filename');
    choose(p,{ filename:'/Documents', basename:'Documents', webdavUrl:'https://file.box.heiyu.space/files/home/Documents', owner:'other', saveName:'final.pdf' });
    await waitFor(() => Array.from(document.documentElement.children)
      .some(e => e.shadowRoot?.textContent.includes('Saved to cloud')), 'cloud write did not finish');
    const external = document.createElement('a'); external.href='https://other.example/api/artifacts/x/download'; external.download='x'; external.click();
    check(directClicks === 1 && !chooser(), 'intercepted external URL');
    const blob = URL.createObjectURL(new Blob(['outline']));
    const local = document.createElement('a'); local.href = blob; local.download = 'outline.json'; local.click(); URL.revokeObjectURL(blob);
    p = await waitPicker(); p.getRootNode().querySelector('.tab:not(.active)').click();
    check(await waitFor(() => localFile, 'local download did not start') === 'outline', 'local export lost a revoked blob');
  `);
  assert.equal(result.downloads, 1);
  assert.deepEqual(result.puts, [['/__lazycat_file_bridge/Documents/final.pdf', 'other', '*', 'PDF bytes']]);
});

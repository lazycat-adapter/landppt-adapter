import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const inject = name => new Function('ctx', readFileSync(new URL('../content/injects/' + name, import.meta.url), 'utf8'));
const capture = inject('auth-request.js');
const confirm = inject('auth-response.js');
const host = 'landppt.box.heiyu.space';
const login = '/auth/login';
const change = '/auth/change-password';
const record = { username: 'Alice@example.org', password: 'oldpass' };
const loginSuccess = { status: 302, headers: { Location: '/dashboard', 'Set-Cookie': 'session_id=native-session; HttpOnly; Path=/' } };

function operation(path, values, persist = new Map(), headers = {}, uid = 'member') {
  const form = Object.fromEntries(Object.entries(values).map(([name, value]) => [name, [value]]));
  const incoming = new Headers({ Origin: 'https://' + host, 'Sec-Fetch-Site': 'same-origin', 'Content-Type': 'application/x-www-form-urlencoded', ...headers });
  const ctx = { request: { path, method: 'POST', host }, safe_uid: uid, headers: incoming, persist, flow: new Map(), body: { getForm: () => form } };
  capture(ctx);
  return ({ status = 200, headers = {}, html = '', responseUid = uid }) => {
    const outgoing = new Headers(headers);
    confirm({ ...ctx, safe_uid: responseUid, status, headers: { get: n => outgoing.get(n), getValues: n => outgoing.has(n) ? [outgoing.get(n)] : [] }, body: { getText: () => html } });
  };
}

function registered() {
  const store = new Map();
  operation(login, record, store)(loginSuccess);
  return store;
}

test('stores a password only after the native login both redirects and establishes a session', () => {
  const store = new Map();
  const finish = operation(login, record, store);
  assert.equal(store.size, 0);
  for (const failure of [{}, { status: 302, headers: { Location: '/dashboard' } }, { ...loginSuccess, headers: { ...loginSuccess.headers, Location: '/auth/login' } }]) {
    finish(failure);
    assert.equal(store.size, 0);
  }
  finish(loginSuccess);
  assert.deepEqual([...store.values()], [record]);
});

test('ignores cross-origin submissions, anonymous requests, and changed LazyCat users', () => {
  for (const [headers, uid, responseUid] of [
    [{ Origin: 'https://other.example' }, 'member', 'member'],
    [{ 'Sec-Fetch-Site': 'cross-site' }, 'member', 'member'],
    [{}, '', ''], [{}, 'member', 'other'],
  ]) {
    const store = new Map();
    operation(login, record, store, headers, uid)({ ...loginSuccess, responseUid });
    assert.equal(store.size, 0);
  }
});

function profileResponse(username, email, success, error = null) {
  const data = { page: 'profile', profile: { username, email }, success, error };
  return { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8' }, html: '<script id="antdData" type="application/json">' + JSON.stringify(data) + '</script>' };
}

test('only rotates the remembered account after its confirmed password change', () => {
  const store = registered();
  const values = { current_password: record.password, new_password: 'newpass', confirm_password: 'newpass' };
  const changePassword = (response, form = values) => operation(change, form, store)(response);
  changePassword(profileResponse('bob', 'bob@example.org', '密码修改成功'));
  changePassword(profileResponse('alice', 'alice@example.org', null, '当前密码错误'));
  const success = profileResponse('alice', 'alice@example.org', '密码修改成功');
  changePassword(success, { ...values, current_password: 'not stored' });
  assert.deepEqual([...store.values()], [record]);
  const slowLogin = operation(login, record, store);
  changePassword(success);
  slowLogin(loginSuccess);
  assert.deepEqual([...store.values()], [{ ...record, password: 'newpass' }]);
});

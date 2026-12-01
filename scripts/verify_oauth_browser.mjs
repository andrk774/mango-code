// Real Gitea OAuth check. Requires the local isolated .runtime/oauth-user.json fixture.
import { chromium } from '../frontend/node_modules/@playwright/test/index.mjs';
import fs from 'node:fs';
import assert from 'node:assert/strict';

const user = JSON.parse(fs.readFileSync('.runtime/oauth-user.json', 'utf8'));
const browser = await chromium.launch({ headless: true, channel: 'msedge' });
try {
  const page = await browser.newPage();
  await page.goto('http://localhost:8088/auth/gitea/start');
  await page.locator('input[name=user_name]').fill(user.username);
  await page.locator('input[name=password]').fill(user.password);
  await page.locator('button[type=submit]').last().click();
  await page.waitForURL(url => url.pathname === '/login/oauth/authorize' || url.origin === 'http://localhost:8088');
  if (new URL(page.url()).pathname === '/login/oauth/authorize') {
    await page.locator('button[type=submit]').filter({ hasText: /Authorize|Авторизация/ }).click();
  }
  await page.waitForURL('http://localhost:8088/');
  const response = await page.request.get('http://localhost:8088/api/session');
  assert.equal(response.status(), 200);
  assert.ok(JSON.stringify(await response.json()).includes(user.username));
  const cookies = await page.context().cookies();
  assert.ok(cookies.find(cookie => cookie.name === 'mango_session' && cookie.httpOnly));
  const created = await page.request.post('http://localhost:8088/api/forge/repos', {
    headers: { 'X-Mango-Request': '1', Origin: 'http://localhost:8088' },
    data: { name: 'oauth-browser-' + Date.now(), require_ci: true },
  });
  assert.equal(created.status(), 201, 'OAuth user must be able to create a protected repository');
  console.log('Real OAuth PKCE browser login and authenticated session: PASS');
  console.log('OAuth protected repository creation: PASS');
} finally {
  await browser.close();
}

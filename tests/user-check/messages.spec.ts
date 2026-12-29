import type { Locator, Page, Route } from '@playwright/test';
import { readdirSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { checkPage, expect, expectScanResults, fixtures, isApi, scanPasted, test } from './helpers';

// A success, progress or "this job" message may only show when it is true, and
// a failure must say so (#123, #146, #151). These tests find the copy buttons
// and server calls themselves, so a new one is checked without being listed.

const visibleText = (page: Page) => page.locator('body').innerText();
const count = (text: string, re: RegExp) => (text.match(new RegExp(re.source, 'gi')) ?? []).length;

async function enterClinic(page: Page) {
  await page.goto('/clinic');
  await page.locator('#clinicCode').fill(fixtures.clinic_code);
  await page.locator('#codeBtn').click();
  await expect(page.locator('#scanForm')).toBeVisible();
}

async function scanInClinic(page: Page, job = fixtures.job_description) {
  await page.locator('#jobDescription').fill(job);
  await page.locator('#resumeText').fill(fixtures.cv_text);
  await page.locator('#scanBtn').click();
  await expect(page.locator('#results')).toBeVisible();
}

async function pasteAndScan(page: Page, job: string) {
  await page.goto('/');
  await page.locator('.tab-btn[data-tab="paste"]').click();
  await page.locator('#resumeText').fill(fixtures.cv_text);
  await page.locator('#jobDescription').fill(job);
  await page.locator('#scanBtn').click();
  await expectScanResults(page);
}

test.describe('Copy buttons tell the truth', () => {
  // Every page state that has copy buttons, and how many it must have at least.
  const PAGES: [string, number, (page: Page) => Promise<unknown>][] = [
    ['results page', 5, async (page) => {
      await scanPasted(page);
      await page.locator('#generateCoverLetterBtn').click();
      await expect(page.locator('#coverLetterOutput')).toBeVisible();
    }],
    ['share page', 3, (page) => page.goto('/share')],
    ['clinic', 5, async (page) => {
      await enterClinic(page);
      await scanInClinic(page);
      await page.locator('#rewriteBtn').click();
      await expect(page.locator('#rewrite')).toBeVisible();
      await page.locator('#fallback summary').click();
    }],
  ];

  // How the browser treats copying: [new clipboard, old execCommand].
  type Clipboard = { api: 'works' | 'refuses' | 'missing'; old: boolean };
  const setClipboard = (page: Page, mode: Clipboard) =>
    page.evaluate(({ api, old }) => {
      const w = window as any;
      w.copiedText = null;
      const writeText = async (text: string) => {
        if (api === 'refuses') throw new DOMException('Write permission denied.', 'NotAllowedError');
        w.copiedText = text;
      };
      Object.defineProperty(navigator, 'clipboard', { configurable: true, value: api === 'missing' ? undefined : { writeText } });
      document.execCommand = () => {
        if (old) w.copiedText = (document.activeElement as HTMLTextAreaElement).value;
        return old;
      };
      // Take away the last button's message, so each button has to show its own.
      const toast = document.getElementById('toast');
      if (toast) toast.style.display = 'none';
      document.querySelectorAll('[role=status]').forEach((el) => (el.textContent = ''));
    }, mode);

  for (const [label, atLeast, open] of PAGES) {
    test(`${label}: every copy button says "copied" only when it copied`, async ({ page }) => {
      await page.addInitScript(() => Object.defineProperty(navigator, 'share', { configurable: true, value: undefined }));
      await open(page);
      const ids = await page.evaluate(() =>
        [...document.querySelectorAll<HTMLElement>('button')]
          .filter((b) => b.offsetParent && /copy/i.test(`${b.textContent} ${b.id} ${b.className} ${b.ariaLabel} ${b.title}`))
          .map((b, i) => (b.dataset.copyCheck = String(i))),
      );
      expect(ids.length, 'copy buttons found').toBeGreaterThanOrEqual(atLeast);

      for (const mode of [
        { api: 'refuses', old: false },
        { api: 'missing', old: false },
        { api: 'refuses', old: true },
        { api: 'works', old: false },
      ] as Clipboard[]) {
        for (const id of ids) {
          const button = page.locator(`[data-copy-check="${id}"]`);
          await setClipboard(page, mode);
          const name = `"${(await button.innerText()).trim()}" (clipboard ${mode.api}, old way ${mode.old ? 'works' : 'refuses'})`;
          const before = await visibleText(page);
          await button.click();
          const said = async (re: RegExp) => count(await visibleText(page), re) - count(before, re);
          const worked = async () => page.evaluate(() => (window as any).copiedText as string | null);
          await expect.poll(async () => (await said(/copied/)) > 0 || (await said(/could not copy/)) > 0 || name.includes('Could not copy'),
            { message: `${name} says nothing` }).toBe(true);
          // A button's new name is not read out, so a live region has to say it too.
          await expect.poll(() => page.evaluate(() =>
            [...document.querySelectorAll('[role=status], [role=alert], [aria-live]')].map((el) => el.textContent).join(' ')),
            { message: `${name} is not announced` }).toMatch((await worked()) ? /copied/i : /could not copy/i);
          if (await worked()) {
            await expect.poll(() => said(/copied/), { message: `${name} copied but does not say so` }).toBeGreaterThan(0);
          } else {
            expect(mode.api, `${name} did not copy`).not.toBe('works');
            await expect.poll(() => visibleText(page), { message: `${name} hides the failure` }).toMatch(/could not copy/i);
            expect(await said(/copied/), `${name} says it copied, but nothing was copied`).toBeLessThanOrEqual(0);
          }
        }
        // "Copied" on a button goes back to its name before the next round.
        await expect.poll(async () => page.evaluate(() =>
          [...document.querySelectorAll('[data-copy-check]')].some((b) => /copied/i.test(b.textContent ?? '')))).toBe(false);
      }
    });
  }

  test('pressing a copy button twice gives it its name back', async ({ page }) => {
    await page.goto('/share');
    const button = page.locator('[data-copy-target="shareTextShort"]');
    await button.click();
    await expect(button).toHaveText('Copied');
    await button.click();
    await expect(button).toHaveText('Copy short message', { timeout: 5000 });
    await page.waitForTimeout(2200); // the second press's own timer
    await expect(button).toHaveText('Copy short message');
  });

  test('a report that could not be copied says what to do, and keeps keyboard focus', async ({ page }) => {
    await scanPasted(page);
    await setClipboard(page, { api: 'refuses', old: false });
    await page.locator('#copyReportBtn').focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#toast')).toHaveClass(/toast-error/);
    await expect(page.locator('#toastMessage')).toContainText('Could not copy the report. Use Download report instead.');
    await expect(page.locator('#copyReportBtn')).toBeFocused();
    await checkPage(page, 'report not copied');
  });
});

type Action = {
  calls: string[]; // the addresses this action asks
  progress: RegExp | null; // what the page says while it waits
  success: RegExp | null; // what it may only say once it worked
  failure: string; // where it says that it failed
  open: (page: Page) => Promise<unknown>;
  start: (page: Page) => Promise<unknown>;
};

const ACTIONS: Record<string, Action> = {
  scan: {
    calls: ['/api/scan'],
    progress: /Usually about 20 seconds|taking longer than usual\. Still/i,
    success: /Your keyword coverage/i,
    failure: '#errorMessage',
    open: async (page) => {
      await page.goto('/');
      await page.locator('.tab-btn[data-tab="paste"]').click();
      await page.locator('#resumeText').fill(fixtures.cv_text);
      await page.locator('#jobDescription').fill(fixtures.job_description);
    },
    start: (page) => page.locator('#scanBtn').click(),
  },
  newsletter: {
    calls: ['/api/subscribe'],
    progress: /(Subscribing|Signing|Joining|Sending|Unlocking)[^\n]*(…|\.\.\.)/i,
    success: /Subscribed|Sign-up received/i,
    failure: '#inlineGateError',
    open: async (page) => {
      await scanPasted(page);
      await page.locator('#inlineGateFirstName').fill('Jordan');
      await page.locator('#inlineGateEmail').fill('messages@example.com');
    },
    start: (page) => page.locator('.inline-gate-btn').click(),
  },
  'download the report': {
    calls: ['/api/download-report'],
    progress: /Generating PDF/i,
    success: /PDF report downloaded/i,
    failure: '#toast.toast-error',
    open: scanPasted,
    start: (page) => page.locator('#downloadReportBtn').click(),
  },
  'email the report': {
    calls: ['/api/email-report'],
    progress: /Sending[^\n]*(…|\.\.\.)/i,
    success: /Report sent|sent a confirmation link/i,
    failure: '#emailSendError',
    open: async (page) => {
      await scanPasted(page);
      await page.locator('#emailReportBtn').click();
      await page.locator('#emailInput').fill('messages@example.com');
    },
    start: (page) => page.locator('#sendEmailBtn').click(),
  },
  'email the report once the address is confirmed': {
    calls: ['/api/email-report', '/api/email-report/status'],
    progress: /Sending your report to/i,
    success: /Report sent/i,
    failure: '#emailSendError',
    open: async (page) => {
      await page.route('**/api/email-report/status', (route) => route.fulfill({ json: { confirmed: true } }));
      await scanPasted(page);
      await page.locator('#emailReportBtn').click();
      await page.locator('#emailInput').fill('messages@example.com');
    },
    // The first request sends the confirm link; the second is the report itself.
    start: async (page) => {
      await page.route('**/api/email-report', (route) => route.fulfill({ json: { status: 'confirm_sent' } }), { times: 1 });
      await page.locator('#sendEmailBtn').click();
      await expect(page.locator('#emailWaitStep')).toBeVisible();
      await page.evaluate(() => window.dispatchEvent(new Event('focus'))); // back from the inbox: it checks at once
    },
  },
  'cover letter': {
    calls: ['/api/generate/cover-letter'],
    progress: /Writing(…|\.\.\.)|Writing your first draft/i,
    success: /Edit the text above/i,
    failure: '#coverLetterError',
    open: scanPasted,
    start: (page) => page.locator('#generateCoverLetterBtn').click(),
  },
  'feedback comment': {
    calls: ['/api/feedback'],
    progress: null,
    success: /comment has been sent/i,
    failure: '#feedbackStatus.is-error',
    open: async (page) => {
      await scanPasted(page);
      await page.locator('#feedbackYes').click();
      await page.locator('#feedbackComment').fill('Clear and quick.');
    },
    start: (page) => page.locator('#feedbackSend').click(),
  },
  'clinic code': {
    calls: ['/api/clinic/enter'],
    progress: null,
    success: null,
    failure: '#codeError',
    open: async (page) => {
      await page.goto('/clinic');
      await page.locator('#clinicCode').fill(fixtures.clinic_code);
    },
    start: (page) => page.locator('#codeBtn').click(),
  },
  'clinic scan': {
    calls: ['/api/clinic/scan'],
    progress: /Checking your CV|Writing suggestions|in the queue|Trying again now/i,
    success: /Your result/i,
    failure: '#scanError',
    open: async (page) => {
      await enterClinic(page);
      await page.locator('#jobDescription').fill(fixtures.job_description);
      await page.locator('#resumeText').fill(fixtures.cv_text);
    },
    start: (page) => page.locator('#scanBtn').click(),
  },
  'clinic Canva-ready version': {
    calls: ['/api/clinic/rewrite'],
    progress: /Laying out your CV|in the queue|Trying again now/i,
    success: /Check every line is true/i,
    failure: '#rewriteStatus',
    open: async (page) => {
      await enterClinic(page);
      await scanInClinic(page);
    },
    start: (page) => page.locator('#rewriteBtn').click(),
  },
};

// Called in the background: the page says nothing about them.
const SILENT_CALLS = ['/api/scan-count', '/api/event'];

const FAILURES: [string, (route: Route) => Promise<void>][] = [
  ['the server says no', (route) => route.fulfill({ status: 500, json: { error: 'Something went wrong. Please try again.' } })],
  ['the reply is not from the app', (route) => route.fulfill({ status: 502, contentType: 'text/html', body: '<h1>Bad gateway</h1>' })],
  ['the connection drops', (route) => route.abort('failed')],
];

test.describe('Progress and success messages tell the truth', () => {
  test('every server call the page makes is checked here', () => {
    const folder = fileURLToPath(new URL('../../static/js/', import.meta.url));
    const pages = fileURLToPath(new URL('../../templates/', import.meta.url));
    const called = [folder, pages].flatMap((dir) => readdirSync(dir)
      .filter((name) => /\.(js|html)$/.test(name) && !['builder.js', 'build.html'].includes(name)) // the builder is off (404)
      .flatMap((name) => readFileSync(dir + name, 'utf8').match(/\/api\/[\w/-]+/g) ?? []));
    const checked = [...Object.values(ACTIONS).flatMap((a) => a.calls), ...SILENT_CALLS];
    expect([...new Set(called)].sort()).toEqual([...new Set(checked)].sort());
  });

  for (const [name, action] of Object.entries(ACTIONS)) {
    test(`${name}: progress stops and a failure is said when the request fails`, async ({ page, guard }) => {
      guard.allowConsole.push(/./); // every failure here is on purpose
      await action.open(page);
      for (const [how, fail] of FAILURES) {
        let release = () => {};
        const held = new Promise<void>((resolve) => (release = resolve));
        const address = `**${action.calls[0]}`;
        await page.route(address, async (route) => {
          await held;
          await fail(route);
        });
        await action.start(page);
        if (action.progress) await expect.poll(() => visibleText(page), { message: 'progress while waiting' }).toMatch(action.progress);
        // The last failure's message is gone while a new try runs.
        if (name !== 'clinic Canva-ready version') await expect(page.locator(action.failure)).toBeHidden();
        if (action.success) expect(await visibleText(page), `before it worked: ${how}`).not.toMatch(action.success);
        release();
        const said = page.locator(action.failure);
        await expect(said, `failure message when ${how}`).toBeVisible();
        await expect(said).toContainText(/could not|couldn.t|did not|didn.t|wrong|failed|no connection|error/i);
        const text = await visibleText(page);
        if (action.progress) expect(text, `progress left on screen when ${how}`).not.toMatch(action.progress);
        if (action.success) expect(text, `success claimed when ${how}`).not.toMatch(action.success);
        await page.unroute(address);
      }
    });
  }

  // The tests above fail the request in the browser. Here the app answers for
  // itself while the service behind it is broken, so the app must not say it
  // worked before the service has (#159). tests/test_outside_calls.py fails for
  // a new call to an outside service that has no check like this.
  const OUTSIDE: [string, string, string[]][] = [
    ['newsletter', 'beehiiv', ['down', 'refuses', 'invalid']],
    ['email the report', 'resend', ['down', 'lost']],
    ['email the report once the address is confirmed', 'resend', ['down', 'lost']],
    ['cover letter', 'ai', ['down']],
  ];
  for (const [name, service, modes] of OUTSIDE) {
    test(`${name}: never says it worked when ${service} did not do it`, async ({ page, guard }) => {
      guard.allowConsole.push(/./);
      const action = ACTIONS[name];
      await action.open(page);
      for (const mode of modes) {
        expect((await page.request.post(`/__user-check/${service}/${mode}`)).status()).toBe(200);
        await action.start(page);
        await expect(page.locator(action.failure), `failure message when ${service} is ${mode}`).toBeVisible();
        expect(await visibleText(page), `success claimed when ${service} is ${mode}`).not.toMatch(action.success!);
      }
    });
  }

  test('newsletter: a refused sign-up can be tried again, and stays asked until it works', async ({ page, guard }) => {
    guard.allowConsole.push(/./);
    const mode = (name: string) => page.request.post(`/__user-check/beehiiv/${name}`);
    const card = page.locator('#inlineGateCard');
    const remembered = () => page.evaluate(() => localStorage.getItem('resumeradar_subscribed'));
    await scanPasted(page);
    await expect(page.locator('#scoreHeading')).toBeFocused(); // a new report takes focus a moment after it draws
    await page.locator('#inlineGateFirstName').fill('Jordan');
    await page.locator('#inlineGateEmail').fill('messages@example.com');
    await mode('refuses');
    await page.locator('.inline-gate-btn').focus();
    await page.locator('.inline-gate-btn').evaluate((button) => button.scrollIntoView({ block: 'center', behavior: 'instant' }));
    await page.keyboard.press('Enter');
    await expect(page.locator('#inlineGateError')).toHaveText('Your sign-up did not go through. Check your email address and try again.');
    await expect(page.locator('#toastLive')).toBeEmpty(); // no "Subscribing..." left once it has failed
    await expect(page.locator('#toast')).toBeHidden(); // the message is in sight, so it is said once
    await expect(page.locator('.inline-gate-btn')).toBeFocused();
    await expect(page.locator('#inlineGateEmail')).toHaveValue('messages@example.com');
    expect(await remembered()).toBeNull();
    await card.scrollIntoViewIfNeeded();
    await checkPage(page, 'newsletter sign-up refused');

    // Taken, but still being checked: the same words as for an address already on
    // the list ('sign up from the results page' in flows.spec.ts).
    // Pressing again while it waits asks only once.
    await mode('validating');
    let asked = 0;
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    await page.route('**/api/subscribe', async (route) => {
      asked += 1;
      await held;
      await route.continue();
    });
    await page.keyboard.press('Enter');
    await expect(page.locator('.inline-gate-btn')).toContainText('Subscribing');
    await expect(page.locator('#toastLive')).toHaveText('Subscribing...'); // screen readers hear the wait too
    await page.keyboard.press('Enter');
    release();
    await expect(page.locator('#toastMessage')).toHaveText('Sign-up received. If you’re new to Shola’s Tech Notes, check your inbox for an email.');
    await checkPage(page, 'newsletter sign-up received');
    await expect(card).toBeHidden();
    expect(asked).toBe(1);
    expect(await remembered()).toBe('true');
  });

  // The card is hidden, or off the screen, by the time the sign-up fails.
  const UNDER_THE_BAR = 'scrolling it under the bar';
  for (const leave of ['#rescanUpdatedBtn', '#stickyRescanBtn', '#scanAgainBtn', 'scrolling away', UNDER_THE_BAR]) {
    test(`newsletter: a visitor who left the card by ${leave} still hears that it failed`, async ({ page, guard }) => {
      test.skip(['#stickyRescanBtn', UNDER_THE_BAR].includes(leave) && (page.viewportSize()?.width ?? 0) > 600, 'phones only');
      guard.allowConsole.push(/./);
      let release = () => {};
      const held = new Promise<void>((resolve) => (release = resolve));
      await page.route('**/api/subscribe', async (route) => {
        await held;
        await route.fulfill({ status: 503, json: { error: 'Your sign-up did not go through.' } });
      });
      await scanPasted(page);
      await expect(page.locator('#scoreHeading')).toBeFocused();
      await page.locator('#inlineGateFirstName').fill('Jordan');
      await page.locator('#inlineGateEmail').fill('messages@example.com');
      await page.locator('.inline-gate-btn').click();
      if (leave === UNDER_THE_BAR) {
        // The button stays in sight just above the bar, and the message lands behind it.
        await expect(page.locator('#stickyCta')).toBeVisible();
        await page.evaluate(() => {
          const top = (selector: string) => document.querySelector(selector)!.getBoundingClientRect();
          window.scrollBy({ top: top('.inline-gate-btn').bottom - top('#stickyCta').top + 1, behavior: 'instant' });
        });
        await expect(page.locator('#stickyCta')).toBeVisible();
      } else {
        if (leave.startsWith('#')) await page.locator(leave).click();
        else await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
        await expect(page.locator('#inlineGateError')).not.toBeInViewport();
      }
      release();
      await expect(page.locator('#toast')).toHaveClass(/toast-error/);
      await expect(page.locator('#toastMessage')).toBeVisible();
      await expect(page.locator('#toastMessage')).toHaveText('Your sign-up did not go through.');
      await expect(page.locator('#toastLive')).toHaveText('Your sign-up did not go through.');
    });
  }

  test('a failure message is not cut short by the message before it', async ({ page, guard }) => {
    guard.allowConsole.push(/./);
    await scanPasted(page);
    await page.route('**/api/download-report', async (route) => {
      await page.waitForTimeout(2500);
      await route.fulfill({ status: 500, json: {} });
    });
    await page.locator('#downloadReportBtn').click();
    await expect(page.locator('#toast')).not.toHaveClass(/toast-error/);
    await expect(page.locator('#toast .toast-icon')).toBeHidden(); // no tick before it worked
    await expect(page.locator('#toast')).toHaveClass(/toast-error/);
    await page.waitForTimeout(1500);
    await expect(page.locator('#toast')).toBeVisible();
    await expect(page.locator('#toast .toast-icon')).toHaveText('!');
  });

  test('screen readers never hear "Generating PDF" after it has failed', async ({ page, guard }) => {
    guard.allowConsole.push(/./);
    await scanPasted(page);
    // Fail at once, inside the short wait before screen reader text is filled in.
    const heard = await page.evaluate(async () => {
      window.fetch = () => Promise.reject(new TypeError('Failed to fetch'));
      const live = document.getElementById('toastLive')!;
      const said: string[] = [];
      new MutationObserver(() => live.textContent && said.push(live.textContent)).observe(live, { childList: true });
      document.getElementById('downloadReportBtn')!.click();
      await new Promise((resolve) => setTimeout(resolve, 500));
      return said;
    });
    expect(heard).toEqual(['Failed to generate PDF. Downloading text version...']);
  });

  for (const [name, start] of [
    ['scan', (page: Page) => page.locator('#scanBtn').click()],
    ['Canva-ready version', (page: Page) => page.locator('#rewriteBtn').click()],
  ] as const) {
    test(`clinic ${name}: asked for the code again, nothing says it is still working`, async ({ page, context, guard }) => {
      guard.allowConsole.push(/status of 401/);
      await enterClinic(page);
      await scanInClinic(page);
      await context.clearCookies();
      await start(page);
      await expect(page.locator('#codeStep')).toBeVisible();
      await page.locator('#clinicCode').fill(fixtures.clinic_code);
      await page.locator('#codeBtn').click();
      await expect(page.locator('#scanForm')).toBeVisible();
      if (name === 'Canva-ready version') await expect(page.locator('#results')).toBeVisible();
      for (const action of Object.values(ACTIONS)) {
        if (action.progress) expect(await visibleText(page)).not.toMatch(action.progress);
      }
      await checkPage(page, `clinic code again after ${name}`);
      await start(page); // and the button works again
      await expect(page.locator(name === 'scan' ? '#results' : '#rewrite')).toBeVisible();
    });
  }

  test('clinic queue: says it is queued only while it is, and stops when it gives up', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 503/);
    await page.clock.install();
    await enterClinic(page);
    await scanInClinic(page);
    const busy = { status: 503, json: { busy: true, error: "The clinic is busy. You're in the queue; trying again in a moment." } };

    // Busy once, then the next try is under way: it is not waiting in the queue any more.
    let calls = 0;
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    await page.route('**/api/clinic/rewrite', async (route) => {
      calls += 1;
      if (calls === 1) return route.fulfill(busy);
      await held;
      await route.continue();
    });
    await page.locator('#rewriteBtn').click();
    await expect(page.locator('#rewriteStatus')).toContainText('in the queue');
    await page.clock.runFor(10_000);
    await expect.poll(() => calls).toBe(2);
    await page.clock.runFor(3_000);
    await expect(page.locator('#rewriteStatus')).toHaveText('Trying again now. This can take up to a minute.');
    release();
    await expect(page.locator('#rewrite')).toBeVisible();
    await page.unroute('**/api/clinic/rewrite');

    // Queued, then a scan for another job finishes: the old version is not asked
    // for again, or it would use up one of the day's 3 for nothing.
    calls = 0;
    await page.route('**/api/clinic/rewrite', (route) => {
      calls += 1;
      return route.fulfill(busy);
    });
    await page.locator('#rewriteBtn').click();
    await expect(page.locator('#rewriteStatus')).toContainText('in the queue');
    await scanInClinic(page, `Staff Nurse\n${fixtures.job_description}`);
    await page.clock.runFor(20_000);
    await page.waitForTimeout(300);
    expect(calls, 'requests for the old job').toBe(1);
    await expect(page.locator('#rewriteStatus')).toBeEmpty();
    await page.unroute('**/api/clinic/rewrite');

    // The scan's step list: no step is marked while queued, and they move again during the retry.
    const step = page.locator('.steps li.now');
    calls = 0;
    const heldScan = new Promise<void>((resolve) => (release = resolve));
    await page.route('**/api/clinic/scan', async (route) => {
      calls += 1;
      if (calls === 1) return route.fulfill(busy);
      await heldScan;
      await route.continue();
    });
    await page.locator('#scanBtn').click();
    await expect(page.locator('#progressText')).toContainText('in the queue');
    await expect(page.locator('.steps li[class]:not([class=""])')).toHaveCount(0);
    await page.clock.runFor(10_000);
    await expect.poll(() => calls).toBe(2);
    await expect(page.locator('#progressText')).toHaveText('Trying again now. This can take up to a minute.');
    await expect(step).toHaveCount(1);
    await page.clock.runFor(15_000);
    await expect(step).toHaveText('Writing suggestions');
    release();
    await expect(page.locator('#results')).toBeVisible();
    await page.unroute('**/api/clinic/scan');

    // Always busy: after the last try nothing is queued any more.
    for (const [path, button, message] of [
      ['rewrite', '#rewriteBtn', '#rewriteStatus'],
      ['scan', '#scanBtn', '#scanErrorText'],
    ]) {
      await page.route(`**/api/clinic/${path}`, (route) => route.fulfill(busy));
      await page.locator(button).click();
      await expect.poll(async () => {
        await page.clock.runFor(10_000);
        return page.locator(message).innerText();
      }, { timeout: 40_000, intervals: [50] }).toContain('Wait a minute, then try again.');
      expect(await visibleText(page)).not.toMatch(/in the queue/i);
    }
  });

  test('clinic: a slow Canva-ready version never lands under another job', async ({ page }) => {
    await enterClinic(page);
    await scanInClinic(page);
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    await page.route('**/api/clinic/rewrite', async (route) => {
      await held;
      await route.continue();
    });
    const late = page.waitForResponse(isApi('/api/clinic/rewrite'));
    await page.locator('#rewriteBtn').click();
    await expect(page.locator('#rewriteStatus')).toContainText('Laying out your CV');
    await scanInClinic(page, `Staff Nurse\n${fixtures.job_description}`);
    await expect(page.locator('#rewriteStatus')).toBeEmpty();
    await expect(page.locator('#rewriteBtn')).toBeEnabled();
    release();
    await (await late).finished();
    await page.waitForTimeout(300);
    await expect(page.locator('#rewrite')).toBeHidden();
    await expect(page.locator('#rewriteStatus')).toBeEmpty();
  });
});

test.describe('"This job" is the job on screen', () => {
  const ANALYST = `Data Analyst\n${fixtures.job_description}`;
  const NURSE = `Staff Nurse\n${fixtures.job_description}`;
  const title = (page: Page): Locator => page.locator('#historyChart .history-chart-title');
  const skip = (page: Page) => page.locator('#inlineGateSkip').click();
  const signUp = async (page: Page) => {
    await page.locator('#inlineGateFirstName').fill('Jordan');
    await page.locator('#inlineGateEmail').fill('this.job@example.com');
    await page.locator('.inline-gate-btn').click();
    await expect(page.locator('#inlineGateCard')).toBeHidden();
  };

  for (const [how, redraw] of [['"No thanks"', skip], ['signing up', signUp]] as const) {
    test(`a scan in another tab does not rename it after ${how}`, async ({ page, context }) => {
      await pasteAndScan(page, ANALYST);
      const other = await context.newPage();
      await pasteAndScan(other, NURSE);
      await expect(title(other)).toHaveText('This job: Staff Nurse');
      await page.bringToFront();
      await redraw(page);
      await expect(page.locator('#historyList .history-entry')).toHaveCount(2); // the list has both jobs
      await expect(title(page)).toHaveText('This job: Data Analyst');
      await page.locator('#scanHistoryCard').scrollIntoViewIfNeeded();
      await checkPage(page, `this job after ${how}`);
    });
  }

  // How the next scan is started. The form stays above the report, so it can be used directly.
  type Next = 'Rescan my updated CV' | 'Start a different job scan' | 'the form';
  const scanNext = async (page: Page, how: Next, job: string, cv: string = fixtures.cv_text) => {
    if (how === 'Rescan my updated CV') await page.locator('#rescanUpdatedBtn').click();
    if (how === 'Start a different job scan') await page.locator('#scanAgainBtn').click();
    await page.locator('.tab-btn[data-tab="paste"]').click();
    await page.locator('#resumeText').fill(cv);
    await page.locator('#jobDescription').fill(job);
    const scanned = page.waitForResponse(isApi('/api/scan'));
    await page.locator('#scanBtn').click();
    await (await scanned).finished();
    await expect(page.locator('#scanBtn')).toBeEnabled();
    await expectScanResults(page);
  };
  const editedLetter = async (page: Page) => {
    await page.locator('#generateCoverLetterBtn').click();
    await expect(page.locator('#coverLetterOutput')).toBeVisible();
    await page.locator('#coverLetterBody').fill('My own edited draft');
  };
  const expectNoLetter = async (page: Page) => {
    await expect(page.locator('#coverLetterOutput')).toBeHidden();
    await expect(page.locator('#coverLetterBody')).toBeEmpty();
  };

  test('a cover letter stays only for "Rescan my updated CV" and the same job', async ({ page }) => {
    await pasteAndScan(page, ANALYST);
    await editedLetter(page);
    await scanNext(page, 'Rescan my updated CV', ANALYST);
    await expect(page.locator('#coverLetterOutput')).toBeVisible();
    await expect(page.locator('#coverLetterBody')).toHaveText('My own edited draft');
    await scanNext(page, 'Rescan my updated CV', NURSE);
    await expectNoLetter(page);
  });

  // An adviser may check several people against one job.
  for (const how of ['Start a different job scan', 'the form'] as const) {
    test(`a cover letter does not show in another person's report for the same job, scanned from: ${how}`, async ({ page }) => {
      await pasteAndScan(page, ANALYST);
      await editedLetter(page);
      await scanNext(page, 'Rescan my updated CV', ANALYST); // one kept letter must not mean kept for good
      await scanNext(page, how, ANALYST, `Robin Other\nrobin.other@example.com\n${fixtures.cv_text}`);
      await expectNoLetter(page);
    });
  }

  // A scan that came back but could not be drawn. Its letter must not wait for the next report.
  for (const odd of [{ strengths: 'Good' }, { quick_wins: [7] }, { cover_letter_points: 'x' }]) {
    test(`a report that stops drawing at ${Object.keys(odd)[0]} leaves no letter behind, then or on the next scan`, async ({ page, guard }) => {
      guard.allowConsole.push(/Scan error/);
      const other = `Robin Other\nrobin.other@example.com\n${fixtures.cv_text}`;
      const oddScan = async (cv: string, job: string) => {
        await page.route('**/api/scan', async (route) => {
          const response = await route.fetch();
          const data = await response.json();
          await route.fulfill({ response, json: { ...data, ai_suggestions: { ...data.ai_suggestions, ...odd } } });
        }, { times: 1 });
        await page.locator('.tab-btn[data-tab="paste"]').click();
        await page.locator('#resumeText').fill(cv);
        await page.locator('#jobDescription').fill(job);
        await page.locator('#scanBtn').click();
        await expect(page.locator('#errorMessage')).toContainText('could not show the report');
      };
      await pasteAndScan(page, ANALYST);
      await editedLetter(page);
      await oddScan(other, NURSE);
      await expectNoLetter(page);

      // "Rescan my updated CV" covers one scan, even one that could not be drawn.
      await scanNext(page, 'the form', ANALYST);
      await editedLetter(page);
      await page.locator('#rescanUpdatedBtn').click();
      await oddScan(fixtures.cv_text, ANALYST);
      await scanNext(page, 'the form', ANALYST, other);
      await expectNoLetter(page);
    });
  }

  test('a cover letter error goes on the next scan, even of the same job', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    await pasteAndScan(page, ANALYST);
    await page.route('**/api/generate/cover-letter', (route) => route.fulfill({ status: 500, json: { error: 'Try again.' } }), { times: 1 });
    await page.locator('#generateCoverLetterBtn').click();
    await expect(page.locator('#coverLetterError')).toBeVisible();
    await scanNext(page, 'Rescan my updated CV', ANALYST);
    await expect(page.locator('#coverLetterError')).toBeHidden();
  });

  for (const [how, fails, next, job] of [
    ['arrives', false, 'another job', NURSE], ['fails', true, 'another job', NURSE],
    ['arrives', false, 'another CV for the same job', ANALYST],
  ] as const) {
    test(`a slow cover letter that ${how} after ${next} is scanned does not show`, async ({ page, guard }) => {
      if (fails) guard.allowConsole.push(/status of 500/);
      await pasteAndScan(page, ANALYST);
      let release = () => {};
      const held = new Promise<void>((resolve) => (release = resolve));
      await page.route('**/api/generate/cover-letter', async (route) => {
        await held;
        if (fails) await route.fulfill({ status: 500, json: { error: 'Something went wrong. Please try again.' } });
        else await route.continue();
      }, { times: 1 });
      const late = page.waitForResponse(isApi('/api/generate/cover-letter'));
      await page.locator('#generateCoverLetterBtn').click();
      await expect(page.locator('#coverLetterLoading')).toBeVisible();
      await scanNext(page, 'Start a different job scan', job);
      await expect(page.locator('#coverLetterLoading')).toBeHidden();
      await expect(page.locator('#generateCoverLetterBtn')).toBeEnabled();
      release();
      await (await late).finished();
      await page.waitForTimeout(300);
      await expect(page.locator('#coverLetterOutput')).toBeHidden();
      await expect(page.locator('#coverLetterError')).toBeHidden();
      await page.locator('#generateCoverLetterBtn').click(); // and a new one can be written
      await expect(page.locator('#coverLetterOutput')).toBeVisible();
    });
  }

  test('a later scan of the same job in another tab is not drawn as this one', async ({ page, context }) => {
    await pasteAndScan(page, ANALYST);
    const other = await context.newPage();
    await pasteAndScan(other, ANALYST);
    await expect(other.locator('#historyChart .history-bar')).toHaveCount(2);
    await skip(page);
    await expect(page.locator('#historyList .history-entry')).toHaveCount(2);
    await expect(page.locator('#historyChart .history-bar')).toHaveCount(0); // nothing before this scan
  });

  test('a scan the browser would not save is not swapped for an older one', async ({ page }) => {
    await pasteAndScan(page, ANALYST);
    await page.locator('#scanAgainBtn').click();
    await page.evaluate(() => {
      const setItem = Storage.prototype.setItem;
      Storage.prototype.setItem = function (key, value) {
        if (key === 'resumeradar_scan_history') throw new DOMException('Full', 'QuotaExceededError');
        return setItem.call(this, key, value);
      };
    });
    await page.locator('.tab-btn[data-tab="paste"]').click();
    await page.locator('#resumeText').fill(fixtures.cv_text);
    await page.locator('#jobDescription').fill(NURSE);
    await page.locator('#scanBtn').click();
    await expectScanResults(page);
    await expect(page.locator('#historyList .history-entry')).toHaveCount(1);
    await expect(title(page)).toHaveCount(0);
    await expect(page.locator('#historyChart .history-bars, #historyChart .history-trend')).toHaveCount(0);
    await expect(page.locator('#historyChart')).toHaveText('This scan could not be saved to your history. Clearing your history may make room for the next one.');
    await page.locator('#scanHistoryCard').scrollIntoViewIfNeeded();
    await checkPage(page, 'scan not saved');
  });
});

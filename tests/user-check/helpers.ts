import { test as base, expect, type Page, type Response } from '@playwright/test';
import { join } from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { mkdirSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const fixtures = JSON.parse(
  readFileSync(fileURLToPath(new URL('./fixtures.json', import.meta.url)), 'utf8'),
);

const LOCAL_HOSTS = new Set(['127.0.0.1', 'localhost']);
// Web fonts are the only outside files the pages ask for. They are answered
// here with an empty file, so the browser never reaches Google.
const FONT_HOSTS = new Set(['fonts.googleapis.com', 'fonts.gstatic.com']);

type Guard = { blocked: string[]; consoleErrors: string[]; allowConsole: RegExp[] };

export const test = base.extend<{ guard: Guard }>({
  guard: [
    async ({ page, context }, use) => {
      const guard: Guard = { blocked: [], consoleErrors: [], allowConsole: [] };
      // Each test is a new visitor, so one test's rate limits never fail another.
      expect((await page.request.post('/__user-check/reset')).status()).toBe(200);
      await context.grantPermissions(['clipboard-read', 'clipboard-write']);
      await context.route('**/*', (route) => {
        const url = new URL(route.request().url());
        if (url.protocol === 'data:' || url.protocol === 'blob:' || LOCAL_HOSTS.has(url.hostname)) {
          return route.continue();
        }
        if (FONT_HOSTS.has(url.hostname)) {
          return route.fulfill({ status: 200, contentType: 'text/css', body: '' });
        }
        guard.blocked.push(url.href);
        return route.abort('blockedbyclient');
      });
      // Every page in the test, including ones it opens (the confirm link).
      const watch = (p: Page) => {
        p.on('console', (msg) => {
          if (msg.type() === 'error') guard.consoleErrors.push(msg.text());
        });
        p.on('pageerror', (err) => guard.consoleErrors.push(`page error: ${err.message}`));
      };
      watch(page);
      context.on('page', watch);

      await use(guard);

      const unexpected = guard.consoleErrors.filter((text) => !guard.allowConsole.some((re) => re.test(text)));
      expect(guard.blocked, 'the page tried to reach an outside address').toEqual([]);
      expect(unexpected, 'console errors').toEqual([]);
      const serverBlocked = await (await page.request.get('/__user-check/blocked')).json();
      expect(serverBlocked, 'the server tried to reach an outside address').toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

/** How far the page runs past its right edge at this text size, and what sticks out. */
function sidewaysScroll(page: Page, fontSize: string) {
  return page.evaluate((fontSize) => {
    const root = document.documentElement;
    root.style.fontSize = fontSize;
    const px = root.scrollWidth - root.clientWidth;
    const widest = [...document.querySelectorAll<HTMLElement>('body *')]
      .filter((el) => px > 0 && el.getBoundingClientRect().right > root.clientWidth + 1)
      .slice(0, 5)
      .map((el) => el.id || el.className || el.tagName);
    root.style.fontSize = '';
    return { px, widest };
  }, fontSize);
}

/** axe (WCAG 2.1 A and AA) on the page as it is now, control heights, and no sideways scroll, also with enlarged text or a zoomed page. */
export async function checkPage(page: Page, label: string) {
  // Let fade-ins finish first, or axe measures half-faded text as low contrast.
  // Spinners loop forever, so only wait for animations that end.
  await page.waitForFunction(() =>
    document
      .getAnimations()
      .every((a) => a.playState !== 'running' || a.effect?.getTiming().iterations === Infinity),
  );
  // docs/DESIGN.md: controls are 44px high, keyword tags 32px. Links inside a
  // sentence and a tick box inside its own label (the label is the target) don't count.
  const short = await page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>('button, a, summary, input, textarea')]
      .filter((el) => {
        const box = el.getBoundingClientRect();
        if (box.width < 2 || box.height < 2 || el.closest('label')) return false;
        if (el.matches('a') && getComputedStyle(el).display === 'inline') return false;
        return box.height < (el.matches('.keyword-tag') ? 32 : 44) - 0.5;
      })
      .map((el) => `${el.id || el.className || el.tagName} ${Math.round(el.getBoundingClientRect().height)}px`),
  );
  expect(short, `${label}: controls shorter than docs/DESIGN.md allows`).toEqual([]);
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze();
  const summary = results.violations.map(
    (v) => `${v.id} (${v.impact}): ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`,
  );
  expect(summary, `axe violations on ${label}`).toEqual([]);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, `sideways scroll on ${label} (px)`).toBeLessThanOrEqual(0);
  // docs/DESIGN.md: no sideways scroll with text at 200%, nor on a phone with
  // the browser's page zoom at 200%, which leaves 195px (iPhone Safari).
  expect(await sidewaysScroll(page, '200%'), `sideways scroll on ${label} with text at 200%`).toEqual({ px: 0, widest: [] });
  const size = page.viewportSize();
  if (size && size.width < 600) {
    await page.setViewportSize({ width: 195, height: size.height });
    const zoomed = await sidewaysScroll(page, '');
    await page.setViewportSize(size);
    expect(zoomed, `sideways scroll on ${label} at 195px`).toEqual({ px: 0, widest: [] });
  }
  // USER_CHECK_SCREENSHOTS=<folder> keeps a screenshot of every checked page.
  const dir = process.env.USER_CHECK_SCREENSHOTS;
  if (dir) {
    mkdirSync(dir, { recursive: true });
    const name = `${label.replace(/[^a-z0-9]+/gi, '-')}-${test.info().project.name}.png`;
    await page.screenshot({ path: join(dir, name), fullPage: false });
  }
}

/** Fill the job description and paste the sample CV, then scan. */
export async function scanPasted(page: Page, job = fixtures.job_description) {
  await page.goto('/');
  await page.locator('.tab-btn[data-tab="paste"]').click();
  await page.locator('#resumeText').fill(fixtures.cv_text);
  await page.locator('#jobDescription').fill(job);
  await page.locator('#scanBtn').click();
  await expectScanResults(page);
}

/**
 * Wait for the scan to end in results or an error, and fail at once on an
 * error with its text. Waiting for a response by URL would hang until the
 * test timeout when the scan calls the wrong address.
 */
export async function expectScanResults(page: Page) {
  const results = page.locator('#results');
  const error = page.locator('#errorMessage');
  await expect
    .poll(async () => (await results.isVisible()) || (await error.isVisible()), {
      message: 'scan finished with results or an error',
      timeout: 30_000,
    })
    .toBe(true);
  if (await error.isVisible()) {
    throw new Error(`scan showed an error instead of results: ${(await error.innerText()).trim()}`);
  }
  // The app moves focus to the score just after the results show. Going on sooner
  // lets that take focus out of whatever the test opens next.
  await expect(page.locator('#scoreHeading'), 'focus moves to the score').toBeFocused();
  await expect(results).toBeVisible();
  await expect(page.locator('#scoreNumber')).toHaveText(/\d/);
}

export function isApi(path: string) {
  return (r: Response) => new URL(r.url()).pathname === path;
}

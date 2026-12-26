// Each test.describe block matches a row in docs/feature-map.md.
import type { Page } from '@playwright/test';
import { test, expect, fixtures, checkPage, scanPasted, expectScanResults, isApi } from './helpers';

test.describe('Scan with a CV and a job description', () => {
  test('home page loads and passes axe', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('h1')).toBeVisible();
    await expect(page.locator('#scanBtn')).toBeVisible();
    await checkPage(page, 'home');
  });

  test('scan with an uploaded DOCX shows the results page', async ({ page }) => {
    const docx = await (await page.request.get('/__user-check/sample-cv.docx')).body();
    await page.goto('/');
    await page.locator('#resumeFile').setInputFiles({
      name: 'sample_cv.docx',
      mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      buffer: docx,
    });
    await expect(page.locator('#fileName')).toHaveText('sample_cv.docx');
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#scanBtn').click();
    await expectScanResults(page);
    await expect(page.locator('#missingKeywords')).not.toBeEmpty();
  });

  test('scan with pasted text shows the results page with suggestions', async ({ page }) => {
    await scanPasted(page);
    await expect(page.locator('#scoreHeading')).toContainText(/keyword coverage|match/i);
    await expect(page.locator('#aiSuggestions')).toContainText('Clear SQL and Python work'); // from the fake Claude reply
    await expect(page.locator('#matchedKeywords')).not.toBeEmpty();
    // One list of what to do first; the quick wins are with the AI suggestions.
    await expect(page.getByRole('heading', { name: 'Start with these improvements' })).toHaveCount(0);
    await expect(page.locator('#aiSuggestions h3', { hasText: 'Quick wins' })).toHaveCount(1);
    // Category lines give a count, not a percentage that doesn't match it.
    const counts = await page.locator('#categoryBars .category-bar:not(.subscore-bar) .category-score').allTextContents();
    expect(counts.length).toBeGreaterThan(0);
    for (const text of counts) expect(text).toMatch(/^(\d+ of \d+ found|\d+ found(, aim for \d+)?)$/);
    // With AI working, no "AI is missing" wording shows.
    await expect(page.locator('#aiRestNote')).toBeHidden();
    await expect(page.locator('#coverLetterAiNote')).toBeHidden();
    await expect(page.locator('#resultsJump a[href="#aiCard"]')).toBeVisible();
    // The "why": a term met in other words says how the CV puts it.
    await expect(page.locator('#matchedKeywords .keyword-why')).toContainText('your CV says “dashboards”');
    await checkPage(page, 'results');
  });

  test('a quick win Claude sends as an object still shows its text', async ({ page }) => {
    await page.route('**/api/scan', async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      json.ai_suggestions.quick_wins = [{ suggestion: 'Add a real figure to one bullet' }, {}];
      await route.fulfill({ response, json });
    });
    await scanPasted(page);
    const section = page.locator('#aiSuggestions .ai-section', { hasText: 'Quick wins' });
    await expect(section.locator('.ai-item')).toHaveText(['Add a real figure to one bullet']);
  });

  test('ten past scans with a long job title fit the scan history card', async ({ page }) => {
    await scanPasted(page);
    // Nine more copies of the saved scan, at the widest label, then one real rescan.
    await page.evaluate(() => {
      const key = 'resumeradar_scan_history';
      const [first] = JSON.parse(localStorage.getItem(key) || '[]');
      const copies = Array.from({ length: 9 }, (_, i) => ({ ...first, id: `copy-${i}`, score: 100, jdSnippet: 'Senior '.repeat(8) }));
      localStorage.setItem(key, JSON.stringify([first, ...copies]));
    });
    await scanPasted(page);
    const card = page.locator('#scanHistoryCard');
    await expect(card.locator('.history-bar')).toHaveCount(10);
    const spill = await card.evaluate((el) => {
      const edge = el.getBoundingClientRect().right;
      return [...el.querySelectorAll('.history-bar, .history-bar-score, .history-entry')].filter((x) => x.getBoundingClientRect().right > edge).length;
    });
    expect(spill, 'parts of the history outside its card').toBe(0);
    await checkPage(page, 'scan history');
  });

  test('example report runs a scan', async ({ page }) => {
    await page.goto('/');
    await page.locator('#demoScanBtn').click();
    await expectScanResults(page);
    await expect(page.locator('#exampleNote')).toContainText('example report for a made-up CV');
    await expect(page.locator('#scoreHeading')).toContainText('Example keyword coverage');
    // Nothing that is only about the visitor's own CV.
    for (const id of ['#rescanUpdatedBtn', '[data-share-job]', '#scanHistoryCard']) {
      await expect(page.locator(id)).toBeHidden();
    }
    // The cover letter is for the example's job, though the form is empty.
    const call = page.waitForRequest('**/api/generate/cover-letter');
    await page.locator('#generateCoverLetterBtn').click();
    expect((await call).postData()).toContain('Senior Software Engineer');
    await checkPage(page, 'example report');
  });

  test('example report keeps the text already in the form and stays out of scan history', async ({ page }) => {
    await page.goto('/');
    await page.locator('.tab-btn[data-tab="paste"]').click();
    await page.locator('#resumeText').fill(fixtures.cv_text);
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#demoScanBtn').click();
    await expectScanResults(page);
    expect(await page.evaluate(() => localStorage.getItem('resumeradar_scan_history'))).toBeNull();
    await page.locator('#exampleScanBtn').click();
    await expect(page.locator('#results')).toBeHidden();
    await expect(page.locator('#resumeText')).toHaveValue(fixtures.cv_text);
    await expect(page.locator('#jobDescription')).toHaveValue(fixtures.job_description);
    // The visitor's own scan then shows a normal report, and is saved.
    await page.locator('#scanBtn').click();
    await expectScanResults(page);
    await expect(page.locator('#exampleNote')).toBeHidden();
    await expect(page.locator('#scoreHeading')).toContainText('Your keyword coverage');
    await expect(page.locator('#rescanUpdatedBtn')).toBeVisible();
    const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('resumeradar_scan_history') || '[]'));
    expect(saved).toHaveLength(1);
  });

  test('scan with nothing filled in shows an error', async ({ page, guard }) => {
    // The browser's own form check, or the app's error box: either way no scan.
    guard.allowConsole.push(/status of 400/);
    await page.goto('/');
    await page.locator('#jobDescription').evaluate((el) => el.removeAttribute('required'));
    await page.locator('#scanBtn').click();
    await expect(page.locator('#errorMessage')).toBeVisible();
    await expect(page.locator('#results')).toBeHidden();
    await checkPage(page, 'scan error');
  });
});

// The scan must be fully useful when AI is not: the daily budget is spent,
// or Claude fails (outage, timeout, missing key). AI advice is an extra.
for (const [state, label] of [
  ['budget-spent', 'the daily AI budget is spent'],
  ['down', 'Claude is down'],
] as const) {
  test.describe(`Results with no AI: ${label}`, () => {
    test.beforeEach(async ({ page }) => {
      expect((await page.request.post(`/__user-check/ai/${state}`)).status()).toBe(200);
    });

    test('the report is complete and says plainly that AI advice is missing', async ({ page }) => {
      await scanPasted(page);
      await expect(page.locator('#aiRestNote')).toBeVisible();
      await expect(page.locator('#aiRestNote')).toContainText('AI suggestions are not available right now');
      await expect(page.locator('#aiRestNote')).toContainText('Everything else in this report works without AI');
      // Everything that needs no AI is there.
      await expect(page.locator('#scoreNumber')).toHaveText(/\d+%/);
      await expect(page.locator('#topMissingKeywords')).toBeVisible();
      await expect(page.locator('#missingKeywords')).not.toBeEmpty();
      await expect(page.locator('#matchedKeywords')).not.toBeEmpty();
      await expect(page.locator('#coverLetterPoints .cover-point')).not.toHaveCount(0);
      await expect(page.locator('#atsFormatting')).not.toBeEmpty();
      // Nothing claims AI, and the AI card (which would only repeat the
      // priorities) and its jump link are gone.
      await expect(page.locator('#aiCard')).toBeHidden();
      await expect(page.locator('#resultsJump a[href="#aiCard"]')).toBeHidden();
      await expect(page.locator('#results')).not.toContainText(/AI-powered|Rule-based analysis|temporarily unavailable/);
      await checkPage(page, `results no AI ${state}`);
    });

    test('the cover letter writer says it needs AI and what still works', async ({ page, guard }) => {
      guard.allowConsole.push(/status of 50[03]/);
      await scanPasted(page);
      await expect(page.locator('#coverLetterAiNote')).toBeVisible();
      const button = page.locator('#generateCoverLetterBtn');
      await button.scrollIntoViewIfNeeded();
      const call = page.waitForResponse(isApi('/api/generate/cover-letter'));
      await button.click();
      expect((await call).status()).toBe(state === 'budget-spent' ? 503 : 500);
      await expect(page.locator('#coverLetterError')).toContainText(
        state === 'budget-spent' ? 'temporarily unavailable' : 'Could not generate cover letter',
      );
      // The note above already says the key points work, so the error doesn't repeat it.
      await expect(page.locator('#coverLetterError')).not.toContainText('key points above');
      await expect(page.locator('#coverLetterAiNote')).toContainText('The key points above work without it.');
      await expect(button).toBeEnabled();
      await checkPage(page, `cover letter no AI ${state}`);
    });

    test('the PDF report still downloads', async ({ page }) => {
      await scanPasted(page);
      const download = page.waitForEvent('download');
      await page.locator('#downloadReportBtn').click();
      const path = await (await download).path();
      const { readFileSync } = await import('node:fs');
      expect(readFileSync(path).subarray(0, 4).toString()).toBe('%PDF');
    });

    test('the report email still sends once confirmed', async ({ page, context }) => {
      const address = `no-ai.${state}.${test.info().project.name}@example.com`;
      await scanPasted(page);
      await page.locator('#emailReportBtn').click();
      await page.locator('#emailInput').fill(address);
      await page.locator('#sendEmailBtn').click();
      await expect(page.locator('#emailWaitText')).toContainText(address);
      const outbox = async () => (await (await page.request.get('/__user-check/outbox')).json()) as any[];
      const confirm = (await outbox()).find((m) => m.to.includes(address) && /Confirm/.test(m.subject));
      const token = /confirm-email\?t=([^\s"&]+)/.exec(confirm?.text ?? '')?.[1];
      expect(token, 'confirm link in the email').toBeTruthy();
      const inbox = await context.newPage();
      await inbox.goto(`/confirm-email?t=${token}`);
      await inbox.getByRole('button').first().click();
      await expect(inbox.locator('body')).toContainText(/confirmed/i);
      await inbox.close();
      await page.bringToFront();
      await page.evaluate(() => window.dispatchEvent(new Event('focus')));
      await expect(page.locator('#toastMessage')).toContainText(`Report sent to ${address}`, { timeout: 20_000 });
      const report = (await outbox()).find((m) => m.to.includes(address) && /Your ResumeRadar Report/.test(m.subject));
      expect(report?.attachments).toEqual(['ResumeRadar_Report.pdf']);
      expect(report?.html, 'the email must not claim AI advice').not.toContain('AI suggestions');
    });

    test('AI failing after an AI scan: the writer error says what still works', async ({ page, guard }) => {
      guard.allowConsole.push(/status of 50[03]/);
      // The scan runs with AI; the AI goes before the visitor asks for a letter.
      expect((await page.request.post('/__user-check/ai/ok')).status()).toBe(200);
      await scanPasted(page);
      await expect(page.locator('#coverLetterAiNote')).toBeHidden();
      expect((await page.request.post(`/__user-check/ai/${state}`)).status()).toBe(200);
      const call = page.waitForResponse(isApi('/api/generate/cover-letter'));
      await page.locator('#generateCoverLetterBtn').click();
      expect((await call).status()).toBe(state === 'budget-spent' ? 503 : 500);
      await expect(page.locator('#coverLetterError')).toContainText('The cover letter key points above work without AI.');
    });

    test('the draft writer works again once AI is back, and the note goes', async ({ page }) => {
      await scanPasted(page);
      await expect(page.locator('#coverLetterAiNote')).toBeVisible();
      expect((await page.request.post('/__user-check/ai/ok')).status()).toBe(200);
      const call = page.waitForResponse(isApi('/api/generate/cover-letter'));
      await page.locator('#generateCoverLetterBtn').click();
      expect((await call).status()).toBe(200);
      await expect(page.locator('#coverLetterBody')).toContainText('Sample reply from the user check');
      await expect(page.locator('#coverLetterAiNote')).toBeHidden();
    });
  });
}

test.describe('Cover letter', () => {
  test('writes a cover letter from the scan', async ({ page }) => {
    await scanPasted(page);
    const button = page.locator('#generateCoverLetterBtn');
    await button.scrollIntoViewIfNeeded();
    const call = page.waitForResponse(isApi('/api/generate/cover-letter'));
    await button.click();
    expect((await call).status()).toBe(200);
    await expect(page.locator('#coverLetterBody')).toContainText('Sample reply from the user check');
    await checkPage(page, 'cover letter');
  });

  test('after 5 letters the page shows the daily limit message', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 429/);
    await scanPasted(page);
    await expect(page.locator('#generateCoverLetterBtn')).toContainText('Free, 5 a day');
    for (let i = 0; i < 5; i++) {
      const r = await page.request.post('/api/generate/cover-letter', {
        data: { resume_text: fixtures.cv_text + ' v' + i, job_description: fixtures.job_description },
      });
      expect(r.status()).toBe(200);
    }
    const button = page.locator('#generateCoverLetterBtn');
    await button.scrollIntoViewIfNeeded();
    const call = page.waitForResponse(isApi('/api/generate/cover-letter'));
    await button.click();
    expect((await call).status()).toBe(429);
    await expect(page.locator('#coverLetterError'))
      .toHaveText('Daily limit reached (5 per day). Try again tomorrow.');
    await checkPage(page, 'cover letter daily limit');
  });
});

test.describe('Bullet and summary tools (off with the builder)', () => {
  // Only the builder page used these, so their AI routes are off with it.
  for (const route of ['/api/tools/enhance-bullet', '/api/tools/generate-summary']) {
    test(`${route} is off`, async ({ page }) => {
      const res = await page.request.post(route, {
        data: { bullet_text: 'Built weekly sales dashboards for store managers',
                resume_text: fixtures.cv_text, job_description: fixtures.job_description },
      });
      expect(res.status()).toBe(404);
    });
  }
});

test.describe('Report: download and email', () => {
  test('download the PDF report', async ({ page }) => {
    await scanPasted(page);
    const download = page.waitForEvent('download');
    await page.locator('#downloadReportBtn').click();
    const file = await download;
    expect(file.suggestedFilename()).toMatch(/\.pdf$/);
    const path = await file.path();
    const { readFileSync } = await import('node:fs');
    expect(readFileSync(path).subarray(0, 4).toString()).toBe('%PDF');
  });

  test('a wrong address shows its error by the field, or in front of the email dialog', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 400/);
    await scanPasted(page);
    await page.locator('#emailReportBtn').click();
    const input = page.locator('#emailInput');
    await input.fill('not-an-address');
    await page.locator('#sendEmailBtn').click();
    await expect(page.getByRole('alert').filter({ hasText: 'Please provide a valid email address.' })).toBeVisible();
    await expect(input).toHaveAttribute('aria-invalid', 'true');
    await expect(input).toHaveAccessibleDescription('Please provide a valid email address.');
    await expect(input).toBeFocused();
    await checkPage(page, 'email dialog error');
    // Typing clears it. An address only the server refuses gets the toast.
    await input.fill('jordan@example');
    await expect(page.locator('#emailError')).toBeEmpty();
    await expect(input).not.toHaveAttribute('aria-invalid');
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#toast')).toBeVisible();
    const inFront = await page.locator('#toast').evaluate((toast) => {
      const box = toast.getBoundingClientRect();
      return toast.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
    });
    expect(inFront, 'the error is in front of the dialog').toBe(true);
  });

  test('email dialog fits above the keyboard, also with page zoom', async ({ page }) => {
    // iPhone Safari with Page Zoom at 200% and the keyboard open: a 195px page,
    // a short visible area as wide as the page, and a scale of 2.
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.addInitScript(() => {
      const fake = Object.assign(new EventTarget(), { width: 195, height: 215, offsetTop: 0, scale: 2 });
      Object.defineProperty(window, 'visualViewport', { value: fake });
    });
    await scanPasted(page);
    await page.setViewportSize({ width: 195, height: 380 });
    await page.locator('#emailReportBtn').click();
    await page.locator('#emailInput').focus();
    await page.evaluate(() => window.visualViewport!.dispatchEvent(new Event('resize')));
    for (const id of ['#cancelModal', '#sendEmailBtn', '#emailInput']) {
      const box = await page.locator(id).boundingBox();
      expect(box!.y, `${id} top`).toBeGreaterThanOrEqual(0);
      expect(box!.y + box!.height, `${id} bottom, above the keyboard`).toBeLessThanOrEqual(215);
    }
    const covered = await page.locator('#emailInput').evaluate((el) => {
      const box = el.getBoundingClientRect();
      return document.elementFromPoint(box.x + 20, box.bottom - 4) !== el;
    });
    expect(covered, 'the buttons cover the email field').toBe(false);

    // The keyboard stays open after a wrong address, so its error must fit too.
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailError')).toHaveText(/valid email/);
    const error = (await page.locator('#emailError').boundingBox())!;
    const buttons = (await page.locator('#emailFormStep .modal-actions').boundingBox())!;
    expect(error.y, 'error top').toBeGreaterThanOrEqual(0);
    expect(error.y + error.height, 'error bottom, above the pinned buttons').toBeLessThanOrEqual(buttons.y + 1);
  });

  test('email the report: confirm email, press confirm, report arrives', async ({ page, context }) => {
    const address = `jordan.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailModal')).toBeVisible();
    await checkPage(page, 'email dialog');
    await page.locator('#emailInput').fill(address);
    await expect(page.locator('#sendEmailBtn')).toContainText('Send link');
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailWaitText')).toContainText(address);
    // The page must stay open, so the only close control is the ✕ on the box.
    await expect(page.locator('#emailModal').getByRole('button', { name: 'Close' })).toHaveCount(1);

    const outbox = async () => (await (await page.request.get('/__user-check/outbox')).json()) as any[];
    const confirm = (await outbox()).find((m) => m.to.includes(address) && /Confirm/.test(m.subject));
    expect(confirm, 'confirm email in the fake outbox').toBeTruthy();
    const token = /confirm-email\?t=([^\s"&]+)/.exec(confirm.text)?.[1];
    expect(token, 'confirm link in the email').toBeTruthy();

    // Open the link the way the inbox would (on this local server, not the live site).
    const inbox = await context.newPage();
    await inbox.goto(`/confirm-email?t=${token}`);
    await checkPage(inbox, 'confirm page');
    await inbox.getByRole('button').first().click();
    await expect(inbox.locator('body')).toContainText(/confirmed/i);
    await inbox.close();

    await page.bringToFront();
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await expect(page.locator('#toastMessage')).toContainText(`Report sent to ${address}`, { timeout: 20_000 });
    const report = (await outbox()).find((m) => m.to.includes(address) && /Your ResumeRadar Report/.test(m.subject));
    expect(report, 'report email in the fake outbox').toBeTruthy();
    expect(report.attachments).toEqual(['ResumeRadar_Report.pdf']);
    expect(report.html).toContain('AI suggestions');
  });

  // Presses the confirm button in the newest confirm email, as the inbox would.
  const outbox = async (page: Page) => (await (await page.request.get('/__user-check/outbox')).json()) as any[];
  async function confirmNewest(page: Page, address: string) {
    const confirms = (await outbox(page)).filter((m) => m.to.includes(address) && /Confirm/.test(m.subject));
    const token = /confirm-email\?t=([^\s"&]+)/.exec(confirms.at(-1).text)?.[1];
    const inbox = await page.context().newPage();
    await inbox.goto(`/confirm-email?t=${token}`);
    await inbox.getByRole('button').first().click();
    await expect(inbox.locator('body')).toContainText(/confirmed/i);
    await inbox.close();
    await page.bringToFront();
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  }
  async function askForReport(page: Page, address: string) {
    await page.locator('#emailReportBtn').click();
    await page.locator('#emailInput').fill(address);
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailWaitText')).toContainText(address);
  }

  test('a report waiting for confirmation still arrives after another scan', async ({ page }) => {
    const address = `earlier.${test.info().project.name}@example.com`;
    await scanPasted(page);
    const shownScore = async () => /\d+%/.exec((await page.locator('#scoreHeadingValue').textContent())!)![0];
    const score = await shownScore();
    await askForReport(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    expect(await shownScore(), 'the two reports can be told apart').not.toBe(score);
    // The box names the earlier request, so it is never hidden.
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailWaitText')).toHaveText(`The report from your earlier scan is waiting for you to confirm ${address}.`);
    await checkPage(page, 'email dialog earlier scan');
    await confirmNewest(page, address);
    await expect(page.locator('#toastMessage')).toHaveText(`The report from your earlier scan was sent to ${address}.`, { timeout: 20_000 });
    await expect(page.locator('#emailModal')).toBeHidden();
    const reports = (await outbox(page)).filter((m) => m.to.includes(address) && /Your ResumeRadar Report/.test(m.subject));
    expect(reports).toHaveLength(1);
    expect(reports[0].subject).toContain(score); // the report that was asked for
  });

  test('starting on the newest report then cancelling keeps the earlier request', async ({ page }) => {
    const address = `kept.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    await page.getByRole('button', { name: 'Email the newest instead' }).click();
    await page.locator('#cancelModal').click();
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailWaitText')).toContainText(`waiting for you to confirm ${address}`);
    await page.locator('#closeModal').click();
    await confirmNewest(page, address);
    await expect(page.locator('#toast')).toContainText(`The report from your earlier scan was sent to ${address}.`, { timeout: 20_000 });
  });

  test('"Use a different address" ends the wait, so a mistyped address never gets the report', async ({ page }) => {
    const address = `typo.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, address);
    await page.locator('#emailChangeBtn').click();
    await page.locator('#cancelModal').click();
    let asked = 0;
    page.on('request', (r) => { if (r.url().includes('/api/email-report')) asked += 1; });
    await confirmNewest(page, address);
    await page.waitForTimeout(6000); // longer than one 5-second check
    expect(asked, 'the page stopped asking').toBe(0);
    expect((await outbox(page)).filter((m) => /Your ResumeRadar Report/.test(m.subject))).toHaveLength(0);
  });

  test('"Use a different address" still ends the wait if another scan finishes while the box is open', async ({ page }) => {
    const address = `typo2.${test.info().project.name}@example.com`;
    await scanPasted(page);
    let release = () => {};
    const held = new Promise<void>((done) => { release = done; });
    await page.route('**/api/scan', async (route) => { await held; await route.continue(); });
    await page.locator('#demoScanBtn').click();
    await askForReport(page, address); // on the first report, while the next scan runs
    release();
    await expect(page.locator('#scoreHeading')).toContainText('Example');
    await page.getByRole('button', { name: 'Use a different address' }).click();
    await page.locator('#cancelModal').click();
    let asked = 0;
    page.on('request', (r) => { if (r.url().includes('/api/email-report')) asked += 1; });
    await confirmNewest(page, address);
    await page.waitForTimeout(6000); // longer than one 5-second check
    expect(asked, 'the page stopped asking').toBe(0);
    expect((await outbox(page)).filter((m) => /Your ResumeRadar Report/.test(m.subject))).toHaveLength(0);
  });

  test('a request from an earlier scan can be cancelled', async ({ page }) => {
    const address = `dropped.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, address);
    await expect(page.locator('#emailDropBtn')).toBeHidden();
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    await page.getByRole('button', { name: 'Cancel request' }).click();
    await expect(page.locator('#toast')).toContainText('The report from your earlier scan will not be sent.');
    let asked = 0;
    page.on('request', (r) => { if (r.url().includes('/api/email-report')) asked += 1; });
    await confirmNewest(page, address);
    await page.waitForTimeout(6000); // longer than one 5-second check
    expect(asked, 'the page stopped asking').toBe(0);
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailInput')).toBeVisible();
  });

  test('nothing offers to cancel once the report is being sent', async ({ page }) => {
    const address = `slow.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailDropBtn')).toBeVisible();
    let release = () => {};
    const held = new Promise<void>((done) => { release = done; });
    await page.route('**/api/email-report', async (route) => { await held; await route.continue(); });
    await confirmNewest(page, address);
    await expect(page.locator('#emailWaitText')).toContainText('Address confirmed. Sending', { timeout: 20_000 });
    await expect(page.locator('#emailDropBtn')).toBeHidden();
    await expect(page.locator('#emailChangeBtn')).toBeHidden();
    await checkPage(page, 'email dialog sending');
    release();
    await expect(page.locator('#toast')).toContainText(`The report from your earlier scan was sent to ${address}.`, { timeout: 20_000 });
    // The buttons are back for the next request.
    await askForReport(page, address);
    await expect(page.locator('#emailChangeBtn')).toBeVisible();
  });

  test('the sent message shows while the form is on screen', async ({ page }) => {
    const address = `form.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await expect(page.locator('#results')).toBeHidden();
    await confirmNewest(page, address);
    await expect(page.locator('#toast')).toBeVisible({ timeout: 20_000 });
    await expect(page.locator('#toast')).toContainText(`Report sent to ${address}!`);
  });

  test('an earlier report that fails to send says so', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `failed.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.route('**/api/email-report', (route) => route.fulfill({ status: 500, json: { error: 'x' } }));
    await confirmNewest(page, address);
    await expect(page.locator('#toastMessage')).toHaveText('The report from your earlier scan could not be sent. Please run that scan again.', { timeout: 20_000 });
  });

  test('the newest report can be emailed instead of an earlier one', async ({ page }) => {
    const address = `newer.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    await page.getByRole('button', { name: 'Email the newest instead' }).click();
    await page.locator('#emailInput').fill(address);
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailWaitText')).toContainText("We've sent a confirmation link to");
    await expect(page.locator('#emailChangeBtn')).toHaveText('Use a different address');
    await confirmNewest(page, address);
    await expect(page.locator('#toastMessage')).toHaveText(`Report sent to ${address}!`, { timeout: 20_000 });
    expect((await outbox(page)).filter((m) => /Your ResumeRadar Report/.test(m.subject))).toHaveLength(1);
  });
});

test.describe('Share link', () => {
  test('share this job description opens with it filled in', async ({ page }) => {
    await scanPasted(page);
    const button = page.locator('[data-share-job]');
    await button.scrollIntoViewIfNeeded();
    await button.click();
    await expect(page.locator('#shareCard [data-share-status]')).not.toBeEmpty();
    const link = await page.evaluate(() => navigator.clipboard.readText());
    expect(link).toContain('#');
    expect(link).not.toContain('Jordan'); // the CV never goes in the link
    const local = new URL(link);
    await page.goto(`/${local.search}${local.hash}`);
    await expect(page.locator('#jobDescription')).toHaveValue(fixtures.job_description);
    await expect(page.locator('#resumeText')).toHaveValue('');
  });

  test('share page loads and passes axe', async ({ page }) => {
    await page.goto('/share');
    await expect(page.locator('h1')).toBeVisible();
    await checkPage(page, 'share page');
  });
});

test.describe('Newsletter sign-up', () => {
  test('sign up from the results page', async ({ page }) => {
    const address = `tips.${test.info().project.name}@example.com`;
    await scanPasted(page);
    const card = page.locator('#inlineGateCard');
    await expect(card).toBeVisible();
    await page.locator('#inlineGateFirstName').fill('Jordan');
    await page.locator('#inlineGateEmail').fill(address);
    const call = page.waitForResponse(isApi('/api/subscribe'));
    await card.locator('.inline-gate-btn').click();
    expect((await call).status()).toBe(200);
    await expect(page.locator('#toastMessage')).toHaveText('Subscribed to Shola’s Tech Notes.');
    await expect
      .poll(async () => (await (await page.request.get('/__user-check/beehiiv')).json()).map((c: any) => c.email))
      .toContain(address);
  });
});

test.describe('Was this useful?', () => {
  test('vote yes and send a comment', async ({ page }) => {
    await scanPasted(page);
    await page.locator('#feedbackYes').scrollIntoViewIfNeeded();
    await page.locator('#feedbackYes').click();
    await expect(page.locator('#feedbackForm')).toBeVisible();
    await page.locator('#feedbackComment').fill('Clear and quick, thanks.');
    const call = page.waitForResponse(isApi('/api/feedback'));
    await page.locator('#feedbackSend').click();
    expect((await call).status()).toBe(200);
    await expect(page.locator('#feedbackStatus')).toContainText(/thank/i);
  });
});

test.describe('Other pages', () => {
  for (const [label, path] of [
    ['privacy page', '/privacy'],
    ['role guides', '/ats-resume-checker/'],
  ] as const) {
    test(`${label} loads and passes axe`, async ({ page }) => {
      const res = await page.goto(path);
      expect(res?.status()).toBe(200);
      await expect(page.locator('h1')).toBeVisible();
      await checkPage(page, label);
    });
  }

  test('a role page loads and passes axe', async ({ page }) => {
    await page.goto('/ats-resume-checker/');
    const first = page.locator('a[href^="/ats-resume-checker/"]').first();
    const href = await first.getAttribute('href');
    const res = await page.goto(href!);
    expect(res?.status()).toBe(200);
    await checkPage(page, `role page ${href}`);
  });

  test('missing page shows the 404 page', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 404/);
    const res = await page.goto('/no-such-page');
    expect(res?.status()).toBe(404);
    await checkPage(page, '404');
  });
});

test.describe('Builder stays off', () => {
  test('builder routes are 404 and the site files still load', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 404/);
    const builder = await page.goto('/build');
    expect(builder?.status()).toBe(404);
    for (const path of ['/build/anything', '/static/js/builder.js', '/static/css/builder.css']) {
      expect((await page.request.get(path)).status(), path).toBe(404);
    }
    expect((await page.request.post('/api/build/create-checkout', { data: {} })).status()).toBe(404);
    for (const path of ['/static/js/app.js', '/static/css/style.css']) {
      expect((await page.request.get(path)).status(), path).toBe(200);
    }
  });
});

test.describe('Ranked fixes and career-changer mode', () => {
  // Made-up teacher moving into project coordination; not a real person.
  const teacherCv = [
    'Sam Carter', 'sam@example.com | 07700 900123', 'Experience',
    'Primary School Teacher, 2018 to 2025',
    '- Taught classes of 30 pupils', '- Liaised with parents and external agencies',
    '- Organised school trips for 200 families', '- Handled complaints from parents calmly',
    '- Safeguarding lead', 'Education', 'BA Primary Education',
  ].join('\n');
  const coordinatorJob = 'Junior Project Coordinator. Requirements: stakeholder management, project management and strong communication are essential. You must have conflict resolution skills and experience with compliance. Experience with Jira is preferred.';

  test('the priorities list is ranked and career mode shows rewording first', async ({ page }) => {
    await page.goto('/');
    await page.evaluate(() => sessionStorage.removeItem('resumeradar_career_mode'));
    await page.locator('.tab-btn[data-tab="paste"]').click();
    await page.locator('#resumeText').fill(teacherCv);
    await page.locator('#jobDescription').fill(coordinatorJob);
    await page.locator('#scanBtn').click();
    await expectScanResults(page);

    const top = page.locator('#topMissingList > li');
    await expect(top).toHaveCount(3);
    await expect(top.first()).toContainText(/required/);
    await expect(top.first()).toContainText(/keyword match points/);
    await expect(page.locator('#moreFixes')).toBeVisible();

    await page.locator('#careerMode').check();
    await expect(page.locator('#careerStatus')).toContainText(/Found \d+ places/);
    await expect(top.first()).toContainText('Show');
    await expect(top.first()).toContainText(/Your CV says/);
    await checkPage(page, 'career mode');

    // The choice lasts for this tab only (privacy page: visit settings go when the tab closes).
    expect(await page.evaluate(() => sessionStorage.getItem('resumeradar_career_mode'))).toBe('on');
    expect(await page.evaluate(() => localStorage.getItem('resumeradar_career_mode'))).toBeNull();
    await page.locator('#careerMode').uncheck();
    await expect(page.locator('#careerStatus')).toBeEmpty();
    await expect(top.first()).not.toContainText(/Your CV says/);
  });
});

// Clinic mode: a private page for a workshop (backend/clinic.py). serve.py
// opens it with the code in fixtures.json.
test.describe('Clinic mode', () => {
  async function enterClinic(page: import('@playwright/test').Page) {
    await page.goto('/clinic');
    await page.locator('#clinicCode').fill(fixtures.clinic_code.toLowerCase());
    await page.locator('#codeBtn').click();
    await expect(page.locator('#scanForm')).toBeVisible();
  }

  test('a wrong code is refused, the right one opens the form', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 403/);
    await page.goto('/clinic');
    await expect(page.locator('#privacyLine')).toContainText("We don't keep your CV.");
    await checkPage(page, 'clinic code');
    await page.locator('#clinicCode').fill('WRONG-CODE');
    await page.locator('#codeBtn').click();
    await expect(page.locator('#codeError')).toContainText("isn't right");
    await expect(page.locator('#scanForm')).toBeHidden();
    await page.locator('#clinicCode').fill(fixtures.clinic_code);
    await page.locator('#codeBtn').click();
    await expect(page.locator('#scanForm')).toBeVisible();
    // The device cookie keeps it open on reload.
    await page.reload();
    await expect(page.locator('#scanForm')).toBeVisible();
    await expect(page.locator('#codeStep')).toBeHidden();
  });

  test('scan, then a Canva-ready version with copy buttons', async ({ page }) => {
    await enterClinic(page);
    await page.locator('input[name=role][value=ba]').check();
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#resumeText').fill(fixtures.cv_text);
    await page.locator('#scanBtn').click();
    await expect(page.locator('#results')).toBeVisible();
    await expect(page.locator('#scoreValue')).toHaveText(/\d+%|Not scored/);
    await expect(page.locator('#aiSummary')).toContainText('Sample reply from the user check');
    await expect(page.locator('#fixList li').first()).toBeVisible();
    await checkPage(page, 'clinic results');
    await page.locator('#rewriteBtn').click();
    await expect(page.locator('#rewrite')).toBeVisible();
    await expect(page.locator('#rewrite pre').first()).toContainText('Sample reply from the user check');
    await page.getByRole('button', { name: 'Copy skills' }).click();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('Power BI');
    await checkPage(page, 'clinic Canva-ready');
    // Clinic mode saves nothing in the browser.
    expect(await page.evaluate(() => localStorage.length)).toBe(0);
  });

  test('sample advert, tips and the fallback prompt', async ({ page }) => {
    await enterClinic(page);
    await page.locator('input[name=role][value=security]').check();
    await page.locator('#sampleBtn').click();
    await expect(page.locator('#jobDescription')).toHaveValue(/SAMPLE ADVERT.*ISO\/IEC 27001/);
    await page.locator('#tipsPanel summary').click();
    await expect(page.locator('#tipsPanel')).toContainText('Placeholder Keep it to two pages');
    await expect(page.locator('#tipsPanel')).toContainText('Confirmed Use a clear file name');
    await page.locator('#fallback summary').click();
    await page.locator('#copyPrompt').click();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('Do not invent any experience');
    await checkPage(page, 'clinic tips and fallback');
  });

  test('with the AI down the scan still answers with rule-based tips', async ({ page }) => {
    await page.request.post('/__user-check/ai/down');
    await enterClinic(page);
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#resumeText').fill(fixtures.cv_text);
    await page.locator('#scanBtn').click();
    await expect(page.locator('#results')).toBeVisible();
    await expect(page.locator('#aiNote')).toContainText('rule-based');
    await expect(page.locator('#fixList li').first()).toBeVisible();
  });

  test('the clinic is not linked from the public site', async ({ page }) => {
    for (const path of ['/', '/privacy', '/robots.txt', '/sitemap.xml']) {
      const body = await (await page.request.get(path)).text();
      expect(body, path).not.toContain('/clinic');
    }
    const res = await page.request.get('/clinic');
    expect(res.headers()['x-robots-tag']).toBe('noindex, nofollow');
  });
});

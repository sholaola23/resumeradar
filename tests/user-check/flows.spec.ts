// Each test.describe block matches a row in docs/feature-map.md.
import { test, expect, fixtures, checkPage, scanPasted, expectScanResults, isApi } from './helpers';
import { renameSync, rmSync, utimesSync, writeFileSync } from 'node:fs';
import type { Page } from '@playwright/test';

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
    // With AI working, no "AI is missing" wording shows.
    await expect(page.locator('#aiRestNote')).toBeHidden();
    await expect(page.locator('#coverLetterAiNote')).toBeHidden();
    await expect(page.locator('#resultsJump a[href="#aiCard"]')).toBeVisible();
    // The "why": a term met in other words says how the CV puts it.
    await expect(page.locator('#matchedKeywords .keyword-why')).toContainText('your CV says “dashboards”');
    await checkPage(page, 'results');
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
    // Phones show only the first and latest label, but a screen reader still gets all ten.
    const read = await card.locator('.history-bars').ariaSnapshot();
    expect(read.match(/\d+%/g) ?? [], 'scores a screen reader can read').toHaveLength(10);
    const spill = await card.evaluate((el) => {
      const edge = el.getBoundingClientRect().right;
      return [...el.querySelectorAll('.history-bar, .history-bar-score, .history-entry')].filter((x) => x.getBoundingClientRect().right > edge).length;
    });
    expect(spill, 'parts of the history outside its card').toBe(0);
    await checkPage(page, 'scan history');
  });

  test('a higher score always has a taller history bar', async ({ page }) => {
    await scanPasted(page);
    // Newest first, as the app saves them.
    await page.evaluate(() => {
      const key = 'resumeradar_scan_history';
      const [first] = JSON.parse(localStorage.getItem(key) || '[]');
      const scans = [95, 92, 88, 85, 80, 60, 30].map((score, i) => ({ ...first, id: `rising-${i}`, score }));
      localStorage.setItem(key, JSON.stringify(scans));
    });
    // The latest scan is the best one.
    await page.route('**/api/scan', async (route) => {
      const response = await route.fetch();
      await route.fulfill({ response, json: { ...(await response.json()), match_score: 98 } });
    });
    await scanPasted(page);
    const bars = page.locator('#scanHistoryCard .history-bar');
    await expect(bars).toHaveCount(8);
    await expect(page.locator('.history-bar-wrap.latest')).toContainText('98%');
    const heights = await bars.evaluateAll((els) => els.map((el) => el.getBoundingClientRect().height));
    expect(heights.every((h, i) => i === 0 || h > (heights[i - 1] ?? 0)), `bar heights ${heights.map(Math.round).join(', ')}`).toBe(true);
  });

  test('example report runs a scan', async ({ page }) => {
    await page.goto('/');
    await page.locator('#demoScanBtn').click();
    await expectScanResults(page);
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

test.describe('CV file too large', () => {
  const pdf = (size: number) => ({ name: 'big_cv.pdf', mimeType: 'application/pdf', buffer: Buffer.alloc(size, 'x') });
  const LIMIT = 5 * 1024 * 1024;
  const TOO_LARGE = 'Your CV is too large. Please choose a file under 5MB or paste your CV text.';

  for (const [label, file, message] of [
    ['a file over 5 MB', pdf(LIMIT + 1), TOO_LARGE],
    ['a file of the wrong type', { ...pdf(10), name: 'cv.txt', mimeType: 'text/plain' }, 'Please upload a PDF or DOCX file.'],
  ] as const) {
    test(`home page: ${label} is refused and never sent`, async ({ page }) => {
      const sent: string[] = [];
      page.on('request', (r) => { if (r.url().endsWith('/api/scan')) sent.push(r.url()); });
      await page.goto('/');
      await page.locator('#jobDescription').fill(fixtures.job_description);
      await page.locator('#resumeFile').setInputFiles(file);
      await expect(page.locator('#uploadError')).toHaveText(message);
      await checkPage(page, `home ${label}`);
      await page.locator('#scanBtn').click();
      await expect(page.locator('#uploadError')).toContainText('Please upload your CV');
      expect(sent).toEqual([]);
    });
  }

  test('home page: a file of exactly 5 MB gets the reason from the server', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 413/);
    await page.goto('/');
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#resumeFile').setInputFiles(pdf(LIMIT));
    await page.locator('#scanBtn').click();
    await expect(page.locator('#errorMessage')).toHaveText(TOO_LARGE);
    await checkPage(page, 'home exactly 5 MB');
  });

  test('clinic page: a large file is refused beside the file box, or by the server', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 413/);
    await page.goto('/clinic');
    await page.locator('#clinicCode').fill(fixtures.clinic_code);
    await page.locator('#codeBtn').click();
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#resumeFile').setInputFiles(pdf(LIMIT + 1));
    await expect(page.locator('#fileError')).toHaveText(TOO_LARGE);
    await expect(page.locator('#resumeFile')).toHaveValue('');
    await page.locator('#fileError').scrollIntoViewIfNeeded();
    await checkPage(page, 'clinic file over 5 MB');
    await page.locator('#resumeFile').setInputFiles(pdf(LIMIT));
    await expect(page.locator('#fileError')).toBeHidden();
    await page.locator('#scanBtn').click();
    await expect(page.locator('#scanErrorText')).toHaveText(TOO_LARGE);
    await expect(page.locator('#retryBtn')).toBeHidden(); // the same file can't work
    await checkPage(page, 'clinic exactly 5 MB');
  });

  // Each kind of file the server refuses. The rest (test_too_large_requests.py)
  // come back marked the same way. The last column makes the fake server give
  // that answer to the next upload, as such a file is slow to make for real.
  const REFUSED = [
    ['too large', pdf(LIMIT), 'too large', ''],
    ['unreadable', pdf(1000), 'PDF', ''],
    ['of the wrong type', { ...pdf(10), name: 'cv.txt', mimeType: 'text/plain' }, 'PDF or DOCX', ''],
    ['too complex', pdf(1000), 'more complex than we can process', 'TOO_HEAVY'],
    ['too long', pdf(1000), 'more text than a CV usually does', 'TOO_MUCH_TEXT'],
    ['partly unreadable', pdf(1000), 'Could not read that PDF', 'PDF_UNREADABLE'],
    ['sent after several slow ones', pdf(1000), 'last few files took a long time', 'PAUSED'],
  ] as const;
  const refuseNextUpload = async (page: Page, answer: string) => {
    if (answer) expect((await page.request.post(`/__user-check/next-upload/${answer}`)).status()).toBe(200);
  };

  for (const [label, file, message, answer] of REFUSED) {
    test(`home page: text pasted after a file that is ${label} is what gets scanned`, async ({ page, guard }) => {
      guard.allowConsole.push(/status of 4(00|13|29)/);
      await refuseNextUpload(page, answer);
      await page.goto('/');
      await page.locator('#jobDescription').fill(fixtures.job_description);
      await page.locator('#resumeFile').setInputFiles(file);
      const refusal = page.locator('#uploadError:visible, #errorMessage:visible');
      if (!(await refusal.count())) await page.locator('#scanBtn').click();
      await expect(refusal).toContainText(message);
      await page.locator('.tab-btn[data-tab="paste"]').click();
      await page.locator('#resumeText').fill(fixtures.cv_text);
      await page.locator('#scanBtn').click();
      await expectScanResults(page);
    });

    for (const order of ['before', 'after'] as const) {
      test(`clinic page: text pasted ${order} a file that is ${label} is what gets scanned`, async ({ page, guard }) => {
        guard.allowConsole.push(/status of 4(00|13|29)/);
        await refuseNextUpload(page, answer);
        await page.goto('/clinic');
        await page.locator('#clinicCode').fill(fixtures.clinic_code);
        await page.locator('#codeBtn').click();
        await page.locator('#jobDescription').fill(fixtures.job_description);
        if (order === 'before') await page.locator('#resumeText').fill(fixtures.cv_text);
        await page.locator('#resumeFile').setInputFiles(file);
        await page.locator('#scanBtn').click();
        await expect(page.locator('#scanErrorText')).toContainText(message);
        await expect(page.locator('#resumeFile')).toHaveValue('');
        if (order === 'after') await page.locator('#resumeText').fill(fixtures.cv_text);
        await page.locator('#scanBtn').click();
        await expect(page.locator('#results')).toBeVisible();
        await expect(page.locator('#scanError')).toBeHidden();
      });
    }
  }

  for (const path of ['/', '/clinic']) {
    test(`${path}: a job advert just under the limit, with line breaks, is scanned`, async ({ page }) => {
      await page.goto(path);
      if (path === '/clinic') {
        await page.locator('#clinicCode').fill(fixtures.clinic_code);
        await page.locator('#codeBtn').click();
      } else {
        await page.locator('.tab-btn[data-tab="paste"]').click();
      }
      const advert = `${fixtures.job_description}\n`.repeat(100).replace(/(.{60}) /g, '$1\n').slice(0, 19_990);
      await page.locator('#jobDescription').fill(advert);
      await page.locator('#resumeText').fill(fixtures.cv_text);
      await page.locator('#scanBtn').click();
      await expect(page.locator('#results')).toBeVisible({ timeout: 30_000 });
    });
  }

  test('clinic page: a file that arrives while others are read is kept and sent again', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 503/);
    await refuseNextUpload(page, 'BUSY');
    const docx = await (await page.request.get('/__user-check/sample-cv.docx')).body();
    await page.goto('/clinic');
    await page.locator('#clinicCode').fill(fixtures.clinic_code);
    await page.locator('#codeBtn').click();
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#resumeFile').setInputFiles({ name: 'cv.docx', mimeType: 'application/octet-stream', buffer: docx });
    await page.locator('#scanBtn').click();
    await expect(page.locator('#progressText')).toContainText("You're in the queue");
    await expect(page.locator('#resumeFile')).toHaveValue(/cv\.docx/);
    await expect(page.locator('#results')).toBeVisible({ timeout: 30_000 }); // it waits 4 to 9 seconds
  });

  test('clinic page: whichever was added last, the file or the text, is scanned', async ({ page }) => {
    const docx = await (await page.request.get('/__user-check/sample-cv.docx')).body();
    const file = { name: 'cv.docx', mimeType: 'application/octet-stream', buffer: docx };
    const weaker = 'Shop assistant. Served customers, handled cash and kept the shelves tidy for three years in a busy high street store.';
    await page.goto('/clinic');
    await page.locator('#clinicCode').fill(fixtures.clinic_code);
    await page.locator('#codeBtn').click();
    await page.locator('#jobDescription').fill(fixtures.job_description);
    const scan = async () => {
      const [reply] = await Promise.all([page.waitForResponse(isApi('/api/clinic/scan')), page.locator('#scanBtn').click()]);
      await expect(page.locator('#results')).toBeVisible();
      return (await reply.json()).resume_text as string;
    };
    await page.locator('#resumeFile').setInputFiles(file);
    const fromFile = await scan();
    expect(fromFile).not.toContain('Shop assistant');
    await page.locator('#resumeText').fill(weaker);
    await expect(page.locator('#resumeFile')).toHaveValue('');
    expect(await scan()).toContain('Shop assistant');
    await page.locator('#resumeFile').setInputFiles(file);
    expect(await scan()).toBe(fromFile);
    await page.locator('#againBtn').click(); // "Check another job" keeps the file
    await page.locator('#jobDescription').fill(fixtures.job_description);
    expect(await scan()).toBe(fromFile);
  });

  test('clinic page: a problem with the job advert keeps the chosen file', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 400/);
    await page.goto('/clinic');
    await page.locator('#clinicCode').fill(fixtures.clinic_code);
    await page.locator('#codeBtn').click();
    await page.locator('#jobDescription').evaluate((el) => el.removeAttribute('maxlength'));
    await page.locator('#jobDescription').fill('word '.repeat(4100));
    await page.locator('#resumeFile').setInputFiles(pdf(1000));
    await page.locator('#scanBtn').click();
    await expect(page.locator('#scanErrorText')).toContainText('job advert is too long');
    await expect(page.locator('#resumeFile')).toHaveValue(/big_cv\.pdf/);
  });
});

// Browsers can't send a file that changed on disk after it was chosen (issue #183).
// Chromium fails the request, Firefox sends a broken one. The page must notice first.
test.describe('CV file changed after it was chosen', () => {
  const FILE_CHANGED = 'Your CV file was changed, moved or deleted after you chose it. Please choose it again or paste your CV text.';
  const LOST = /^Failed to load resource: net::ERR_/;
  const PAGES = [
    { path: '/', api: '/api/scan', error: '#uploadError', other: '#errorMessage', offline: 'Check your connection' },
    { path: '/clinic', api: '/api/clinic/scan', error: '#scanErrorText', other: '#fileError', offline: 'No connection' },
  ];
  // Word saves over the same name. The time is set forward because the browser compares whole seconds.
  const save = (file: string, cv: Buffer) => {
    writeFileSync(file, cv);
    const later = new Date(Date.now() + 60_000);
    utimesSync(file, later, later);
  };

  const openWithFile = async (page: Page, path: string, file: string) => {
    const cv = await (await page.request.get('/__user-check/sample-cv.docx')).body();
    writeFileSync(file, cv);
    await page.goto(path);
    if (path === '/clinic') {
      await page.locator('#clinicCode').fill(fixtures.clinic_code);
      await page.locator('#codeBtn').click();
    }
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#resumeFile').setInputFiles(file);
    return cv;
  };
  // Waits for the reply, as an earlier scan's results can still be showing. The home page moves
  // focus to the score just after, which would take it from whatever the test checks next.
  const scan = async (page: Page, path: string) => {
    const api = path === '/' ? '/api/scan' : '/api/clinic/scan';
    const [reply] = await Promise.all([page.waitForResponse(isApi(api)), page.locator('#scanBtn').click()]);
    expect(reply.status()).toBe(200);
    if (path === '/') await expectScanResults(page);
    else await expect(page.locator('#results')).toBeVisible();
  };

  for (const { path, api, error, other, offline } of PAGES) {
    test(`${path}: a CV edited after a scan has to be chosen again, then it is scanned`, async ({ page }, info) => {
      const file = info.outputPath('my_cv.docx');
      const cv = await openWithFile(page, path, file);
      await scan(page, path);
      save(file, cv);
      const sent: string[] = [];
      page.on('request', (r) => { if (r.url().endsWith(api)) sent.push(r.url()); });
      await page.locator('#scanBtn').click();
      await expect(page.locator(error)).toHaveText(FILE_CHANGED);
      expect(sent, 'the changed file was sent').toEqual([]);
      await expect(page.locator(other)).toBeHidden();
      await expect(page.locator('#resumeFile')).toHaveValue('');
      await expect(page.locator('#scanBtn')).toBeEnabled();
      if (path === '/clinic') await expect(page.locator('#retryBtn')).toBeHidden(); // the same file can't work
      else await expect(page.locator('#dropZone')).toBeFocused();
      await page.locator(error).scrollIntoViewIfNeeded();
      await checkPage(page, `file changed ${path}`);
      await page.locator('#resumeFile').setInputFiles(file);
      await scan(page, path);
      await expect(page.locator(error)).toBeHidden();
    });

    for (const [label, change] of [
      ['renamed or moved', (file: string) => renameSync(file, `${file}.old.docx`)],
      ['deleted', (file: string) => rmSync(file)],
    ] as const) {
      test(`${path}: a CV ${label} before the scan gets the same message, and pasted text still works`, async ({ page }, info) => {
        const file = info.outputPath('my_cv.docx');
        await openWithFile(page, path, file);
        change(file);
        await page.locator('#scanBtn').click();
        await expect(page.locator(error)).toHaveText(FILE_CHANGED);
        if (path === '/') await page.locator('.tab-btn[data-tab="paste"]').click();
        await page.locator('#resumeText').fill(fixtures.cv_text);
        await scan(page, path);
      });
    }

    test(`${path}: a lost connection keeps its own message and the chosen file`, async ({ page, context, guard }, info) => {
      guard.allowConsole.push(LOST, /Scan error/);
      const file = info.outputPath('my_cv.docx');
      const cv = await openWithFile(page, path, file);
      await page.route(`**${api}`, (route) => route.abort('connectionreset')); // online, but the request is lost
      await page.locator('#scanBtn').click();
      await expect(page.locator(path === '/' ? '#errorMessage' : '#scanErrorText')).toContainText(offline);
      await expect(page.locator('#resumeFile')).toHaveValue(/my_cv\.docx/);
      await page.unroute(`**${api}`);
      await scan(page, path);
      // Offline, the connection comes first even if the file can't be read.
      save(file, cv);
      await context.setOffline(true);
      await page.locator('#scanBtn').click();
      await expect(page.locator(path === '/' ? '#errorMessage' : '#scanErrorText')).toContainText(offline);
      await expect(page.locator('#resumeFile')).toHaveValue(/my_cv\.docx/);
      await context.setOffline(false);
    });
  }

  // The file was sent, so the slow scan is the problem, whatever happened to the file since.
  for (const { path, api } of PAGES) {
    test(`${path}: a scan that times out says so, even if the CV was edited meanwhile`, async ({ page, guard }, info) => {
      guard.allowConsole.push(LOST);
      await page.clock.install();
      const file = info.outputPath('my_cv.docx');
      const cv = await openWithFile(page, path, file);
      await page.route(`**${api}`, () => {}); // never answers
      await Promise.all([page.waitForRequest(`**${api}`), page.locator('#scanBtn').click()]);
      save(file, cv);
      await page.clock.fastForward(91_000);
      await expect(page.locator(path === '/' ? '#errorMessage' : '#scanErrorText')).toContainText(path === '/' ? 'taking longer than usual' : 'connection is too slow');
      await expect(page.locator('#resumeFile')).toHaveValue(/my_cv\.docx/);
    });
  }

  test('/clinic: a CV edited while waiting in the queue gets the same message', async ({ page, guard }, info) => {
    guard.allowConsole.push(/status of 503/);
    const file = info.outputPath('my_cv.docx');
    expect((await page.request.post('/__user-check/next-upload/BUSY')).status()).toBe(200);
    await openWithFile(page, '/clinic', file);
    await page.locator('#scanBtn').click();
    await expect(page.locator('#progressText')).toContainText("You're in the queue");
    save(file, Buffer.from('edited'));
    await expect(page.locator('#scanErrorText')).toHaveText(FILE_CHANGED, { timeout: 30_000 }); // it waits 4 to 9 seconds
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

test.describe('Daily scan limit', () => {
  test('past 50 AI scans the report is whole and says why there is no AI advice', async ({ page }) => {
    for (let i = 0; i < 50; i++) {
      const r = await page.request.post('/api/scan', {
        multipart: { resume_text: fixtures.cv_text + ' v' + i, job_description: fixtures.job_description },
      });
      expect((await r.json()).ai_suggestions.ai_powered, `scan ${i + 1}`).toBe(true);
    }
    await scanPasted(page);
    await expect(page.locator('#aiRestNote')).toBeVisible();
    await expect(page.locator('#aiRestNote')).toContainText('50 scans a day from one internet connection');
    await expect(page.locator('#aiRestNote')).toContainText('Everything else in this report works without AI');
    await expect(page.locator('#scoreNumber')).toHaveText(/\d+%/);
    await expect(page.locator('#missingKeywords')).not.toBeEmpty();
    await expect(page.locator('#aiCard')).toBeHidden();
    await page.locator('#aiRestNote').scrollIntoViewIfNeeded();
    await checkPage(page, 'results past the daily scan limit');
    // Cover letters have their own limit, so the writer still works.
    await expect(page.locator('#coverLetterAiNote')).toBeHidden();
    const call = page.waitForResponse(isApi('/api/generate/cover-letter'));
    await page.locator('#generateCoverLetterBtn').click();
    expect((await call).status()).toBe(200);
  });
});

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

  test('a job description made too long after the scan gets a clear message', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 400/);
    await scanPasted(page);
    await page.evaluate((text) => {
      (document.getElementById('jobDescription') as HTMLTextAreaElement).value = text;
    }, 'Python and SQL required. '.repeat(1000));
    const button = page.locator('#generateCoverLetterBtn');
    await button.scrollIntoViewIfNeeded();
    const call = page.waitForResponse(isApi('/api/generate/cover-letter'));
    await button.click();
    expect((await call).status()).toBe(400);
    await expect(page.locator('#coverLetterError'))
      .toHaveText('The job description is too long. Please paste just the job advert (up to 20,000 characters).');
    await expect(button).toBeEnabled();
    await checkPage(page, 'cover letter text too long');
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

  test('download the PDF report for a very long advert with no full stops', async ({ page }) => {
    const skills = 'Python AWS Docker Kubernetes SQL Terraform Ansible Jenkins Java React Angular PostgreSQL MongoDB Redis Kafka Spark Hadoop Tableau Excel Salesforce Azure Linux Git Agile Scrum Jira'.split(' ');
    const advert = 'Required: ' + Array.from({ length: 520 }, (_, i) => `experience of ${skills[i % skills.length]} in a busy team,`).join(' ');
    await scanPasted(page, advert.slice(0, 20_000));
    const download = page.waitForEvent('download');
    await page.locator('#downloadReportBtn').click();
    expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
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
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailWaitText')).toContainText(address);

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
});

test.describe('Copy report and rescan', () => {
  test('copy the report as text', async ({ page }) => {
    await scanPasted(page);
    await page.locator('#copyReportBtn').click();
    await expect(page.locator('#toastMessage')).toContainText('Report copied');
    const text = await page.evaluate(() => navigator.clipboard.readText());
    const score = /MATCH ESTIMATE: (\d+%)/.exec(text)?.[1];
    expect(score, 'score in the copied report').toBeTruthy();
    await expect(page.locator('#scoreNumber')).toHaveText(score!); // the page counts up to it
  });

  test('rescan compares with the last scan, and history can be cleared', async ({ page }) => {
    await scanPasted(page);
    await expect(page.locator('#historyList .history-entry')).toHaveCount(1);
    await expect(page.locator('#historyChart .history-bars')).toHaveCount(0); // one scan: nothing to compare yet
    await expect(page.locator('#rescanComparison')).toBeHidden();
    await page.locator('#rescanUpdatedBtn').click();
    await expect(page.locator('#rescanHint')).toBeVisible();
    await expect(page.locator('#jobDescription')).toHaveValue(fixtures.job_description);
    // A CV with the keywords gone must score lower for the same job.
    await page.locator('#resumeText').fill('Jordan Example\njordan@example.com\nExperience\nShop assistant, 2020 to 2024\n- Served customers at the till and kept the shop floor tidy every day');
    await page.locator('#scanBtn').click();
    await expect(page.locator('#rescanComparison')).toBeVisible();
    await expect(page.locator('#rescanComparison')).toContainText('Keyword coverage decreased by');
    await expect(page.locator('#historyList .history-entry')).toHaveCount(2);
    await checkPage(page, 'rescan comparison');
    await page.locator('#clearHistoryBtn').click();
    await expect(page.locator('#scanHistoryCard')).toBeHidden();
    expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain('jdSnippet');
  });
});

test.describe('Share link', () => {
  test('share this job description opens with it filled in', async ({ page }) => {
    await scanPasted(page);
    const button = page.locator('[data-share-job]');
    await button.scrollIntoViewIfNeeded();
    // Already there while empty, so a screen reader reads the message when it arrives.
    await expect(page.locator('#shareCard').getByRole('status')).toHaveCount(1);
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
    await expect(page.locator('#toastMessage')).toContainText('Subscribed');
    await expect
      .poll(async () => (await (await page.request.get('/__user-check/beehiiv')).json()).map((c: any) => c.email))
      .toContain(address);
  });
});

test.describe('Clear scan history', () => {
  for (const [name, job, score, advice] of [
    ['one saved scan can be cleared', fixtures.job_description, /^\d+%/, 'Scan a revision against the same job'],
    ['a scan with no score can be cleared', 'Come and join us. We are a friendly bunch and we would love to hear from you, whoever you are. Tell us a little about yourself.', /^Not scored/, ''],
  ] as const) {
    test(name, async ({ page }) => {
      await page.goto('/');
      await page.locator('.tab-btn[data-tab="paste"]').click();
      await page.locator('#resumeText').fill(fixtures.cv_text);
      await page.locator('#jobDescription').fill(job);
      await page.locator('#scanBtn').click();
      await expect(page.locator('#historyList .history-entry')).toHaveCount(1);
      await expect(page.locator('#historyList .history-entry-score')).toHaveText(score);
      await expect(page.locator('#historyChart .history-bars')).toHaveCount(0); // a chart needs two scans
      // With no score, a rescan has nothing to compare, so the card does not suggest one.
      await expect(page.locator('#historyChart .history-trend')).toHaveCount(advice ? 1 : 0);
      if (advice) await expect(page.locator('#historyChart .history-trend')).toContainText(advice);
      await page.locator('#scanHistoryCard').scrollIntoViewIfNeeded();
      await checkPage(page, name);
      await page.locator('#clearHistoryBtn').click();
      await expect(page.locator('#scanHistoryCard')).toBeHidden();
      expect(await page.evaluate(() => localStorage.getItem('resumeradar_scan_history'))).toBeNull();
    });
  }

  test('a report that fails to draw is not saved', async ({ page, guard }) => {
    guard.allowConsole.push(/Scan error/);
    const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem('resumeradar_scan_history') ?? '[]').length);
    let odd: Record<string, unknown> = {};
    await page.route('**/api/scan', async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      await route.fulfill({ response, json: { ...json, ai_suggestions: { ...json.ai_suggestions, ...odd } } });
    });
    const scanFails = async () => {
      await page.goto('/');
      await page.locator('.tab-btn[data-tab="paste"]').click();
      await page.locator('#resumeText').fill(fixtures.cv_text);
      await page.locator('#jobDescription').fill(fixtures.job_description);
      await page.locator('#scanBtn').click();
      await expect(page.locator('#errorMessage')).toContainText('We could not reach ResumeRadar');
    };
    // Replies with one field in the wrong shape, each of which stops the report part-way.
    for (odd of [{ strengths: 'Good with data' }, { keyword_suggestions: [null] }, { cover_letter_points: 'Knows SQL' }, { quick_wins: [null] }]) {
      await scanFails();
      expect(await saved(), `scans saved after ${JSON.stringify(odd)}`).toBe(0);
      await expect(page.locator('#scanHistoryCard')).toBeHidden();
    }
    // A failed scan leaves the scan saved before it alone.
    odd = {};
    await scanPasted(page);
    expect(await saved()).toBe(1);
    odd = { strengths: 'Good with data' };
    await scanFails();
    expect(await saved()).toBe(1);
  });

  // Issue #121: both buttons redraw the results, which used to save the scan again.
  for (const [label, dismiss] of [
    ['"No thanks"', (page: Page) => page.locator('#inlineGateSkip').click()],
    ['signing up', async (page: Page) => {
      await page.locator('#inlineGateFirstName').fill('Jordan');
      await page.locator('#inlineGateEmail').fill(`cleared.${test.info().project.name}@example.com`);
      await page.locator('#inlineGateCard .inline-gate-btn').click();
    }],
  ] as const) {
    test(`a cleared scan history stays cleared after ${label}`, async ({ page }) => {
      const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem('resumeradar_scan_history') ?? '[]').length);
      await scanPasted(page);
      await page.locator('#rescanUpdatedBtn').click();
      await page.locator('#scanBtn').click();
      await expect(page.locator('#historyList .history-entry')).toHaveCount(2);
      await expect(page.locator('#historyChart .history-bar')).toHaveCount(2);
      expect(await saved()).toBe(2);
      await page.locator('#clearHistoryBtn').click();
      expect(await saved()).toBe(0);
      await dismiss(page);
      await expect(page.locator('#inlineGateCard')).toBeHidden();
      expect(await saved(), 'scans saved after clearing').toBe(0);
      await expect(page.locator('#scanHistoryCard')).toBeHidden();
    });
  }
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

// A browser that blocks all site data throws on any use of localStorage or
// sessionStorage, and anything can stop a script loading. Neither may put
// what someone typed into a web address, which request logs keep (#139).
test.describe('Private when the browser blocks things', () => {
  const MARKER = 'PRIVATE-MARKER-139';

  // Press a submit button and wait for the browser's own page load.
  async function submitWithoutScript(page: import('@playwright/test').Page, button: string) {
    const load = page.waitForRequest((r) => r.isNavigationRequest());
    await page.locator(button).click();
    await load;
    await page.waitForLoadState();
  }

  // Everything a request can carry: address, referring address and body.
  function recordRequests(page: import('@playwright/test').Page) {
    const seen: string[] = [];
    page.on('request', (r) => seen.push(`${r.method()} ${r.url()} ${r.headers()['referer'] ?? ''} ${r.postData() ?? ''}`));
    return seen;
  }

  test('with site data blocked, a scan works and saves no history', async ({ page }) => {
    await page.addInitScript(() => {
      for (const name of ['localStorage', 'sessionStorage']) {
        Object.defineProperty(window, name, {
          get() {
            throw new DOMException(`Failed to read the '${name}' property from 'Window'`, 'SecurityError');
          },
        });
      }
    });
    await scanPasted(page);
    expect(new URL(page.url()).search).toBe('');
    // The career-changer tick box and newsletter sign-up use storage too.
    await page.locator('#careerMode').check();
    await expect(page.locator('#careerStatus')).not.toBeEmpty();
    await expect(page.locator('#careerMode')).toBeChecked();
    await page.locator('#inlineGateFirstName').fill('Sam');
    await page.locator('#inlineGateEmail').fill('blocked.storage@example.com');
    await page.locator('.inline-gate-btn').click();
    await expect(page.locator('#toastMessage')).toContainText('Subscribed');
    // A second scan: still nothing saved, so no history card.
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#scanBtn').click();
    await expectScanResults(page);
    await expect(page.locator('#scanHistoryCard')).toBeHidden();
    await checkPage(page, 'results with site data blocked');
  });

  for (const path of ['/', '/ats-resume-checker/data-analyst']) {
    test(`with the script stopped, ${path} sends nothing typed and says why`, async ({ page, guard }) => {
      guard.allowConsole.push(/ERR_FAILED/);
      await page.route('**/static/js/app.js*', (route) => route.abort());
      await page.goto(path);
      const seen = recordRequests(page);
      await page.locator('#jobDescription').fill(`${MARKER} job`);
      // The paste tab can't open without the script; fill its box anyway.
      await page.locator('#resumeText').evaluate((el, text) => ((el as HTMLTextAreaElement).value = text), `${MARKER} cv`);
      await submitWithoutScript(page, '#scanBtn');
      expect(seen.join('\n')).not.toContain(MARKER);
      expect(new URL(page.url()).search).toBe('');
      await expect(page.locator('#errorMessage')).toBeInViewport();
      await expect(page.locator('#errorMessage')).toContainText("Your scan didn't start");
      await checkPage(page, `script stopped ${path}`);
    });
  }

  test('with the script stopped, the clinic sends nothing typed and says why', async ({ page, guard }) => {
    guard.allowConsole.push(/ERR_FAILED/);
    await page.route('**/static/js/clinic.js*', (route) => route.abort());
    await page.goto('/clinic');
    const seen = recordRequests(page);
    await page.locator('#clinicCode').fill(MARKER);
    await submitWithoutScript(page, '#codeBtn');
    expect(seen.join('\n')).not.toContain(MARKER);
    await expect(page.locator('#codeError')).toContainText("didn't load");
    await checkPage(page, 'clinic code, script stopped');
    // Once the script loads and the code is accepted, that message is gone.
    await page.unroute('**/static/js/clinic.js*');
    await page.locator('#codeBtn').evaluate((b) => (b as HTMLButtonElement).form!.submit());
    await page.waitForLoadState();
    await page.locator('#clinicCode').fill(fixtures.clinic_code);
    await page.locator('#codeBtn').click();
    await expect(page.locator('#scanForm')).toBeVisible();
    await expect(page.locator('#scanError')).toBeHidden();
    await page.route('**/static/js/clinic.js*', (route) => route.abort());
    // A device that already entered the code lands straight on the scan form.
    await page.goto('/clinic');
    await page.locator('#jobDescription').fill(`${MARKER} job`);
    await page.locator('#resumeText').fill(`${MARKER} cv`);
    await submitWithoutScript(page, '#scanBtn');
    expect(seen.join('\n')).not.toContain(MARKER);
    expect(new URL(page.url()).search).toBe('');
    await expect(page.locator('#scanErrorText')).toContainText("didn't load");
    await expect(page.locator('#scanError')).toBeInViewport();
    await checkPage(page, 'clinic scan, script stopped');
  });

  test('with cookies blocked, the clinic says to allow them', async ({ page, context, guard }) => {
    guard.allowConsole.push(/status of 401/);
    await page.goto('/clinic');
    await page.locator('#clinicCode').fill(fixtures.clinic_code);
    await page.locator('#codeBtn').click();
    await expect(page.locator('#scanForm')).toBeVisible();
    await context.clearCookies();
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#resumeText').fill(fixtures.cv_text);
    await page.locator('#scanBtn').click();
    await expect(page.locator('#codeError')).toContainText('allow cookies');
    await checkPage(page, 'clinic with cookies blocked');
  });
});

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

  test('a file we cannot score says why beside the file, not under the scan button', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 400/);
    await page.goto('/');
    const files = page.locator('#resumeFile');
    const error = page.locator('#uploadError');
    await files.setInputFiles({ name: 'photo.png', mimeType: 'image/png', buffer: Buffer.from('x') });
    await expect(error).toHaveText("That file isn't a PDF or DOCX. Please choose one of those or paste your CV text.");
    // The refused file is dropped, so Scan can't send it.
    expect(await files.evaluate((el: HTMLInputElement) => el.files!.length)).toBe(0);
    const docx = await (await page.request.get('/__user-check/short-cv.docx')).body();
    await files.setInputFiles({
      name: 'short_cv.docx',
      mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      buffer: docx,
    });
    await expect(error).toBeHidden();
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#scanBtn').click();
    await expect(error).toHaveText("We found almost no text in that file, so we can't score it. Please paste your CV text instead.");
    await expect(error).toBeInViewport();
    await expect(page.locator('#removeFile')).toBeFocused();
    await expect(page.locator('#errorMessage')).toBeHidden();
    await expect(page.locator('#results')).toBeHidden();
    await checkPage(page, 'file with almost no text');
    await page.keyboard.press('Enter'); // Remove takes its error with it
    await expect(error).toBeHidden();
    await expect(page.locator('#dropZone')).toBeFocused();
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
    const count = async () => (await (await page.request.get('/api/scan-count')).json()).count as number;
    await page.goto('/');
    const before = await count();
    await page.locator('#demoScanBtn').click();
    await expectScanResults(page);
    expect(await count(), 'the example is not a real scan').toBe(before);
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

  test('the scan count is a plain live number', async ({ page }) => {
    await page.route('**/api/scan-count', (route) => route.fulfill({ json: { count: 9206, velocity: 0 } }));
    await page.goto('/');
    await expect(page.locator('#scanCount')).toHaveText('9,206 scans so far');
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
    const count = async () => (await (await page.request.get('/api/scan-count')).json()).count as number;
    const before = await count();
    await page.locator('#scanBtn').click();
    await expectScanResults(page);
    expect(await count(), 'their own scan counts').toBe(before + 1);
    await expect(page.locator('#exampleNote')).toBeHidden();
    await expect(page.locator('#scoreHeading')).toContainText('Your keyword coverage');
    await expect(page.locator('#rescanUpdatedBtn')).toBeVisible();
    const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('resumeradar_scan_history') || '[]'));
    expect(saved).toHaveLength(1);
  });

  test('a cover letter does not cross between the example report and your own', async ({ page }) => {
    const letter = page.locator('#coverLetterOutput');
    await scanPasted(page);
    await page.locator('#generateCoverLetterBtn').click();
    await expect(letter).toBeVisible();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expectScanResults(page);
    await expect(page.locator('#exampleNote')).toBeVisible();
    await expect(letter).toBeHidden();
    await page.locator('#generateCoverLetterBtn').click();
    await expect(letter).toBeVisible();
    await page.locator('#exampleScanBtn').click();
    await page.locator('#scanBtn').click();
    await expectScanResults(page);
    await expect(page.locator('#exampleNote')).toBeHidden();
    await expect(letter).toBeHidden();
    // The rescan that was started before the example is still compared.
    await expect(page.locator('#rescanComparison')).toContainText('What changed for this job');
    // That comparison is used up: a scan after the example is not compared with an older one.
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#exampleScanBtn').click();
    await page.locator('#scanBtn').click();
    await expectScanResults(page);
    await expect(page.locator('#exampleNote')).toBeHidden();
    await expect(page.locator('#rescanComparison')).toBeHidden();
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
    ['a file of the wrong type', { ...pdf(10), name: 'cv.txt', mimeType: 'text/plain' }, "That file isn't a PDF or DOCX. Please choose one of those or paste your CV text."],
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
  const FILE_UNREADABLE = 'Your CV file could not be read. It may have been changed, moved or deleted. Please choose it again or paste your CV text.';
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
      await expect(page.locator(error)).toHaveText(FILE_UNREADABLE);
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
        await expect(page.locator(error)).toHaveText(FILE_UNREADABLE);
        if (path === '/') await page.locator('.tab-btn[data-tab="paste"]').click();
        await page.locator('#resumeText').fill(fixtures.cv_text);
        await scan(page, path);
      });
    }

    // A cloud-stored file can fail like this on Wi-Fi with no internet. The browser gives the same
    // error as for an edited file, so the page must not say for certain that the file changed.
    test(`${path}: an unchanged CV that can't be read is not blamed on an edit`, async ({ page }, info) => {
      const file = info.outputPath('my_cv.docx');
      await openWithFile(page, path, file);
      const sent: string[] = [];
      page.on('request', (r) => { if (r.url().endsWith(api)) sent.push(r.url()); });
      await page.evaluate(() => {
        const read = FileReader.prototype.readAsArrayBuffer;
        FileReader.prototype.readAsArrayBuffer = function () {
          FileReader.prototype.readAsArrayBuffer = read; // only the first read fails
          setTimeout(() => this.dispatchEvent(new ProgressEvent('error')));
        };
      });
      expect(await page.evaluate(() => navigator.onLine)).toBe(true);
      await page.locator('#scanBtn').click();
      await expect(page.locator(error)).toHaveText(FILE_UNREADABLE);
      expect(sent, 'a file the page could not read was sent').toEqual([]);
      await page.locator('#resumeFile').setInputFiles(file);
      await scan(page, path);
      await expect(page.locator(error)).toBeHidden();
    });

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
    await expect(page.locator('#scanErrorText')).toHaveText(FILE_UNREADABLE, { timeout: 30_000 }); // it waits 4 to 9 seconds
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
        state === 'budget-spent' ? 'free AI allowance for today has been used up. Please try again tomorrow.' : 'Could not generate cover letter',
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

// Issues #143 and #122: Claude can send a reply that is cut off, the wrong
// shape, or not JSON at all. The visitor still gets a whole report.
test.describe('Broken AI replies', () => {
  const scan = fixtures.fake_ai.scan;
  const whole = JSON.stringify(scan);
  const reply = async (page: Page, text: string, stop_reason = 'end_turn') =>
    expect((await page.request.post('/__user-check/ai-reply', { data: { text, stop_reason } })).status()).toBe(200);
  const wholeReport = async (page: Page) => {
    await expect(page.locator('#scoreNumber')).toHaveText(/\d+%/);
    await expect(page.locator('#missingKeywords')).not.toBeEmpty();
    await expect(page.locator('#matchedKeywords')).not.toBeEmpty();
    await expect(page.locator('#coverLetterPoints .cover-point')).not.toHaveCount(0);
    await expect(page.locator('#atsFormatting')).not.toBeEmpty();
    await expect(page.locator('#historyList .history-entry')).toHaveCount(1); // saved last, so nothing stopped the page
    await expect(page.locator('#results')).not.toContainText(/```|[{}]|"\w+":|undefined|\[object/);
  };

  test('a field in the wrong shape is left out and named', async ({ page }) => {
    for (const [field, value, named] of [
      ['strengths', 'Good with data', 'strengths'],
      ['keyword_suggestions', [null], 'how to add keywords'],
      ['cover_letter_points', 'Knows SQL', 'cover letter points'],
      ['rewrite_suggestions', [...scan.rewrite_suggestions, { section: 'Skills' }], 'some of the section rewrites'],
      ['quick_wins', [null], 'quick wins'],
    ] as const) {
      await page.request.post('/__user-check/reset');
      await reply(page, JSON.stringify({ ...scan, [field]: value }));
      await page.goto('/');
      await page.evaluate(() => localStorage.clear());
      await scanPasted(page);
      await wholeReport(page);
      await expect(page.locator('#aiRestNote')).toContainText(`did not come through: ${named}.`);
      await expect(page.locator('#aiSuggestions')).toContainText('Add a real figure to each bullet');
      await expect(page.locator('#coverLetterAiNote')).toBeHidden();
    }
  });

  test("a section rewrite sent under the other list's field names is shown", async ({ page }) => {
    const odd = { section: 'Skills', issue: 'A long list of tools', suggestion: 'Put the tools this job names first' };
    await reply(page, JSON.stringify({ ...scan, rewrite_suggestions: [...scan.rewrite_suggestions, odd] }));
    await scanPasted(page);
    await wholeReport(page);
    await expect(page.locator('#aiSuggestions')).toContainText(scan.rewrite_suggestions[0].suggested_approach);
    await expect(page.locator('#aiSuggestions')).toContainText(odd.issue);
    await expect(page.locator('#aiSuggestions')).toContainText(odd.suggestion);
    await expect(page.locator('#aiRestNote')).not.toContainText('did not come through');
  });

  test('a cut-off reply keeps the finished advice and says what is missing', async ({ page }) => {
    await reply(page, whole.slice(0, whole.indexOf('Only if you have run')), 'max_tokens');
    await scanPasted(page);
    await wholeReport(page);
    await expect(page.locator('#aiSuggestions')).toContainText('Clear SQL and Python work');
    await expect(page.locator('#aiRestNote')).toContainText(
      'did not come through: how to add keywords, section rewrites, quick wins and cover letter points.',
    );
    await page.locator('#aiRestNote').scrollIntoViewIfNeeded();
    await checkPage(page, 'results part of the AI reply missing');
    await page.locator('#copyReportBtn').click();
    await expect(page.locator('#toastMessage')).toContainText('Report copied');
    expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('did not come through: how to add keywords');
    const download = page.waitForEvent('download');
    await page.locator('#downloadReportBtn').click();
    expect(await (await download).failure()).toBeNull();
  });

  test('a long CV and job advert: the page, the copied report and the letter say how much was read', async ({ page }) => {
    await page.goto('/');
    await page.locator('#jobDescription').fill(fixtures.job_description + '\nYou will keep the stock records up to date.'.repeat(80));
    await page.locator('.tab-btn[data-tab="paste"]').click();
    await page.locator('#resumeText').fill(fixtures.cv_text + '\nKept weekly stock records for the shop.'.repeat(200));
    await page.locator('#scanBtn').click();
    await expectScanResults(page);
    const cv = /Your CV is long, so the AI only read about the first \d\d% of it\./;
    const job = /The job description is long, so the AI only read about the first \d\d% of it\./;
    for (const said of [cv, job, /The advice can miss, or be wrong about, anything after that\./, /The keyword results cover all of it\./]) await expect(page.locator('#aiRestNote')).toHaveText(said);
    await expect(page.locator('#aiSuggestions')).toContainText('Clear SQL and Python work');
    await page.locator('#aiRestNote').scrollIntoViewIfNeeded();
    await checkPage(page, 'results long CV');
    await page.locator('#copyReportBtn').click();
    await expect(page.locator('#toastMessage')).toContainText('Report copied');
    expect(await page.evaluate(() => navigator.clipboard.readText())).toMatch(cv);
    await page.locator('#generateCoverLetterBtn').click();
    await expect(page.locator('#coverLetterBody')).not.toBeEmpty();
    for (const said of [cv, job, /Check the letter against your full CV and job description before you send it/]) await expect(page.locator('#coverLetterError')).toHaveText(said);
    await expect(page.locator('#coverLetterError')).toHaveClass('cl-note'); // the letter was written, so not an error
    await page.locator('#coverLetterError').scrollIntoViewIfNeeded();
    await checkPage(page, 'cover letter long CV');
  });

  for (const [name, cvCut, jobCut, advice] of [
    ['only a long CV', true, false, 'Check the letter against your full CV before you send it, for anything it gets wrong or leaves out.'],
    ['only a long job advert', false, true, 'Read the rest of the job description, and add anything important that the letter leaves out.'],
    ['nothing too long', false, false, ''],
  ] as const) {
    test(`${name}: each note names only what was cut`, async ({ page }) => {
      await page.goto('/');
      await page.locator('#jobDescription').fill(fixtures.job_description + (jobCut ? '\nYou will keep the stock records up to date.'.repeat(80) : ''));
      await page.locator('.tab-btn[data-tab="paste"]').click();
      await page.locator('#resumeText').fill(fixtures.cv_text + (cvCut ? '\nKept weekly stock records for the shop.'.repeat(200) : ''));
      await page.locator('#scanBtn').click();
      await expectScanResults(page);
      await expect(page.locator('#aiSuggestions')).toContainText('Clear SQL and Python work');
      await page.locator('#copyReportBtn').click();
      await expect(page.locator('#toastMessage')).toContainText('Report copied');
      const copied = await page.evaluate(() => navigator.clipboard.readText());
      await page.locator('#generateCoverLetterBtn').click();
      await expect(page.locator('#coverLetterBody p')).not.toHaveCount(0); // written
      if (advice) await expect(page.locator('#coverLetterError')).toContainText(`% of it. ${advice}`);
      else await expect(page.locator('#coverLetterError')).toBeHidden();
      const letterNote = (await page.locator('#coverLetterError').textContent()) ?? '';
      for (const text of [(await page.locator('#aiRestNote').textContent()) ?? '', copied, letterNote]) {
        expect(text.includes('Your CV is long')).toBe(cvCut);
        expect(text.includes('The job description is long')).toBe(jobCut);
      }
    });
  }

  test('a reply with nothing usable gives the report without AI', async ({ page }) => {
    for (const text of ['Sorry, I cannot help with that.', '', '{"summary": "Cut o', '```json']) {
      await page.request.post('/__user-check/reset');
      await reply(page, text);
      await page.goto('/');
      await page.evaluate(() => localStorage.clear());
      await scanPasted(page);
      await wholeReport(page);
      await expect(page.locator('#aiRestNote')).toContainText('AI suggestions are not available right now');
      await expect(page.locator('#aiCard')).toBeHidden();
    }
  });

  test('a cut-off cover letter says its ending is missing; an empty one is an error', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    await scanPasted(page);
    await reply(page, 'I build weekly dashboards. I also wrote a rep', 'max_tokens');
    await page.locator('#generateCoverLetterBtn').click();
    await expect(page.locator('#coverLetterBody')).toHaveText('I build weekly dashboards.');
    // A live region, so a screen reader reads the note out. Focus stays on the button.
    await expect(page.getByRole('status').filter({ hasText: 'its ending is missing' })).toBeVisible();
    await expect(page.locator('#generateCoverLetterBtn')).toBeFocused();
    await checkPage(page, 'cover letter cut short');
    await reply(page, '');
    await page.locator('#generateCoverLetterBtn').click();
    await expect(page.locator('#coverLetterError')).toContainText('Could not generate cover letter');
    await expect(page.locator('#coverLetterOutput')).toBeHidden();
  });

  test('an answer that is not ours never blames the connection', async ({ page, guard }) => {
    guard.allowConsole.push(/Failed to load resource|Scan error/);
    await scanPasted(page);
    for (const status of [502, 200]) {
      const html = { status, contentType: 'text/html', body: '<html><body>Bad gateway</body></html>' };
      await page.route('**/api/generate/cover-letter', (route) => route.fulfill(html));
      await page.locator('#generateCoverLetterBtn').click();
      await expect(page.locator('#coverLetterError')).toHaveText('The cover letter could not be written. Please try again in a moment.');
    }
    for (const status of [502, 200]) {
      const html = { status, contentType: 'text/html', body: '<html><body>Bad gateway</body></html>' };
      await page.route('**/api/scan', (route) => route.fulfill(html));
      await page.locator('#scanBtn').click();
      await expect(page.locator('#errorMessage')).toContainText('The scan could not be finished');
      await expect(page.locator('#errorMessage')).not.toContainText(/connection/i);
    }
  });

  test('a failed rescan shows nothing from the last report', async ({ page, guard }) => {
    guard.allowConsole.push(/Failed to load resource|Scan error/);
    await scanPasted(page);
    // Offline, scanning again without pressing "rescan" first.
    await page.route('**/api/scan', (route) => route.abort());
    await page.locator('#scanBtn').click();
    await expect(page.locator('#errorMessage')).toContainText('We could not reach ResumeRadar');
    await expect(page.locator('#results')).toBeHidden();
  });
});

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

  test('editing the job box after the scan does not change the job the letter is for', async ({ page }) => {
    await scanPasted(page);
    await page.locator('#jobDescription').fill('Staff Nurse. Python and SQL required. '.repeat(1000)); // and too long to scan
    const call = page.waitForResponse(isApi('/api/generate/cover-letter'));
    await page.locator('#generateCoverLetterBtn').click();
    const reply = await call;
    expect(reply.request().postDataJSON().job_description).toBe(fixtures.job_description.trim());
    expect(reply.status()).toBe(200);
    await expect(page.locator('#coverLetterOutput')).toBeVisible();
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

  test('a wrong address shows its error by the field', async ({ page, guard }) => {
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
    // Typing clears it. An address only the server refuses gets the same error.
    await input.fill('jordan@exa;mple.com');
    await expect(page.locator('#emailError')).toBeEmpty();
    await expect(input).not.toHaveAttribute('aria-invalid');
    const refused = page.waitForResponse(isApi('/api/email-report'));
    await page.locator('#sendEmailBtn').click();
    expect((await refused).status()).toBe(400);
    await expect(page.locator('#emailError')).toHaveText('Please provide a valid email address.');
    await expect(input).toHaveAttribute('aria-invalid', 'true');
    await expect(input).toBeFocused();
    await expect(page.locator('#emailSendError')).toBeHidden();
  });

  test('a wrong address is also caught on leaving the field, and Cancel still works', async ({ page }) => {
    await scanPasted(page);
    await page.locator('#emailReportBtn').click();
    const input = page.locator('#emailInput');
    await input.press('Tab'); // an empty field is not an error yet
    await expect(page.locator('#emailError')).toBeEmpty();
    await input.fill('jordan@example');
    await expect(page.locator('#emailError')).toBeEmpty(); // nor while typing
    await input.press('Tab');
    await expect(page.locator('#emailError')).toHaveText('Please provide a valid email address.');
    await expect(input).not.toBeFocused();
    await input.fill('jordan@example');
    await page.locator('#cancelModal').click();
    await expect(page.locator('#emailModal')).toBeHidden();
  });

  const NOT_SENT = "The email wasn't sent. Please try again in a few minutes, or download your report instead.";
  const NOT_CONFIRMED = "We couldn't confirm the email was sent. Check your inbox and spam folder before trying again.";
  const askForReport = async (page: Page, address: string) => {
    await page.locator('#emailReportBtn').click();
    await page.locator('#emailInput').fill(address);
    await page.locator('#sendEmailBtn').click();
  };
  const outboxFor = async (page: Page, address: string) =>
    ((await (await page.request.get('/__user-check/outbox')).json()) as any[]).filter((m) => m.to.includes(address));
  // The email box's controls that something else sits on top of.
  const coveredInBox = (page: Page) => page.evaluate(() => ['emailInput', 'cancelModal', 'sendEmailBtn', 'closeModal', 'toastClose'].filter((id) => {
    const el = document.getElementById(id)!;
    const r = el.getBoundingClientRect();
    return ![r.top + 2, r.bottom - 2].every((y) => el.contains(document.elementFromPoint(r.x + r.width / 2, y)));
  }));
  const pressConfirm = async (page: Page, address: string) => {
    const token = /confirm-email\?t=([^\s"&]+)/.exec((await outboxFor(page, address)).at(-1).text)?.[1];
    const inbox = await page.context().newPage();
    await inbox.goto(`/confirm-email?t=${token}`);
    await inbox.getByRole('button').first().click();
    await expect(inbox.locator('body')).toContainText(/confirmed/i);
    await inbox.close();
    await page.bringToFront();
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  };

  test('an email that was refused says so in the box, and the message stays', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    await scanPasted(page);
    await page.request.post('/__user-check/resend/down');
    await askForReport(page, 'jordan@example.com');
    const error = page.locator('#emailSendError');
    await expect(page.locator('#emailModal').getByRole('alert').filter({ hasText: NOT_SENT })).toBeVisible();
    await expect(page.locator('#sendEmailBtn')).toBeFocused();
    await expect(page.locator('#emailInput')).toHaveValue('jordan@example.com');
    await page.waitForTimeout(4000); // longer than the pop-up message it replaced
    await expect(error).toBeInViewport({ ratio: 1 });
    const box = (await error.boundingBox())!;
    const buttons = (await page.locator('#emailFormStep .modal-actions').boundingBox())!;
    expect(box.y + box.height, 'error above the buttons').toBeLessThanOrEqual(buttons.y);
    await checkPage(page, 'email not sent');
    await page.locator('#emailInput').fill('sam@example.com');
    await expect(error).toBeHidden();
    // It really can be tried again.
    await page.request.post('/__user-check/resend/ok');
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailWaitText')).toContainText('sam@example.com');
  });

  const isRoute = /\/api\/email-report$/;
  // Every way the answer can be lost after the email has gone.
  const LOST: Record<string, (page: Page) => Promise<unknown>> = {
    'between us and Resend': (page) => page.request.post('/__user-check/resend/lost'),
    'between us and the visitor': (page) => page.route(isRoute, async (route) => {
      await route.fetch();
      await route.abort('connectionreset');
    }, { times: 1 }),
    'behind a gateway error page': (page) => page.route(isRoute, async (route) => {
      await route.fetch();
      await route.fulfill({ status: 502, contentType: 'text/html', body: '<h1>Bad gateway</h1>' });
    }, { times: 1 }),
    'cut short': (page) => page.route(isRoute, async (route) => {
      await route.fetch();
      await route.fulfill({ status: 200, contentType: 'application/json', body: '{"stat' });
    }, { times: 1 }),
  };
  for (const [how, lose] of Object.entries(LOST)) {
    test(`an answer lost ${how} never says the email failed or was sent`, async ({ page, guard }) => {
      guard.allowConsole.push(/status of 50[02]|ERR_CONNECTION_RESET/);
      const address = `lost.${test.info().project.name}@example.com`;
      await scanPasted(page);
      await lose(page);
      await askForReport(page, address);
      const error = page.locator('#emailSendError');
      await expect(error).toHaveText(NOT_CONFIRMED);
      await expect(page.locator('#toast')).toBeHidden();
      await page.request.post('/__user-check/resend/ok');
      if (how === 'between us and Resend') await checkPage(page, 'email not confirmed');

      // The link did arrive, so pressing it still brings the report, once.
      expect(await outboxFor(page, address)).toHaveLength(1);
      const lostReport = how === 'between us and the visitor';
      if (lostReport) await lose(page);
      await pressConfirm(page, address);
      if (lostReport) {
        // Now the report's own answer is lost: say so, and don't send it again.
        await expect.poll(async () => (await outboxFor(page, address)).length).toBe(2);
        await expect(error).toHaveText(NOT_CONFIRMED);
        await page.evaluate(() => window.dispatchEvent(new Event('focus')));
        await page.waitForTimeout(6000); // past the next check for a confirmed address
      } else {
        await expect(page.locator('#toastMessage')).toContainText(`Report sent to ${address}`, { timeout: 20_000 });
      }
      expect(await outboxFor(page, address)).toHaveLength(2);
    });
  }

  test('a lost report is not sent twice when the page did not see the address confirmed', async ({ page, guard }) => {
    guard.allowConsole.push(/ERR_CONNECTION_RESET/);
    const address = `twice.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, address);
    await page.locator('#emailChangeBtn').click(); // the page stops waiting for the link
    const [link] = await outboxFor(page, address);
    const token = /confirm-email\?t=([^\s"&]+)/.exec(link.text)?.[1] ?? '';
    expect((await page.request.post('/confirm-email', { form: { t: token } })).status()).toBe(200);
    await LOST['between us and the visitor'](page);
    await page.locator('#emailInput').fill(address.toUpperCase());
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailSendError')).toHaveText(NOT_CONFIRMED);
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await page.waitForTimeout(6000); // past the next check for a confirmed address
    const all = (await (await page.request.get('/__user-check/outbox')).json()) as any[];
    expect(all.map((m) => m.attachments.length)).toEqual([0, 1]);
  });

  test('a report that fails while the box is closed says why, and the box shows it when opened', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `closed.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, address);
    await page.locator('#closeModal').click();
    await expect(page.locator('#emailModal')).toBeHidden();
    await page.request.post('/__user-check/resend/down');
    await pressConfirm(page, address);
    await expect(page.locator('#toastMessage')).toHaveText(NOT_SENT);
    await page.waitForTimeout(4000); // longer than a passing message
    await expect(page.locator('#toast')).toBeVisible();
    await expect(page.locator('#emailModal')).toBeHidden();
    await page.setViewportSize({ width: test.info().project.name === 'phone-375' ? 375 : 1280, height: 553 });
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailSendError')).toHaveText(NOT_SENT);
    await expect(page.locator('#emailSendError')).toBeFocused(); // no keyboard over it
    await expect.poll(async () => {
      const box = (await page.locator('#emailSendError').boundingBox())!;
      const buttons = (await page.locator('#emailFormStep .modal-actions').boundingBox())!;
      return box.y >= 0 && box.y + box.height <= buttons.y;
    }, 'the reason is on screen, above the buttons').toBe(true);
    await expect(page.locator('#emailInput')).toHaveValue(address);
    await expect(page.locator('#toast')).toBeHidden(); // said once
    await checkPage(page, 'email box opened after a report failed');
  });

  // The page must never open the box, or put focus on a button, under someone's typing.
  for (const [what, fail] of [
    ['loses one answer', (page: Page) => LOST['between us and the visitor'](page)],
    ['loses every answer', (page: Page) => page.request.post('/__user-check/resend/lost')],
    ['is refused', (page: Page) => page.request.post('/__user-check/resend/down')],
  ] as [string, (page: Page) => Promise<unknown>][]) {
    test(`a report that ${what} while the visitor types does not take their keys`, async ({ page, guard }) => {
      guard.allowConsole.push(/status of 500|ERR_CONNECTION_RESET/);
      const address = `typing.${what.length}.${test.info().project.name}@example.com`;
      await scanPasted(page);
      await askForReport(page, address);
      await expect(page.locator('#emailWaitText')).toContainText(address);
      await page.locator('#closeModal').click();
      await page.locator('#rescanUpdatedBtn').click();
      await page.locator('[data-tab=paste]').click();
      const cv = page.locator('#resumeText');
      await cv.fill('');
      await cv.focus();
      await fail(page);
      let sends = 0;
      page.on('request', (r) => { if (isRoute.test(r.url())) sends += 1; });
      const token = /confirm-email\?t=([^\s"&]+)/.exec((await outboxFor(page, address)).at(-1).text)?.[1] ?? '';
      expect((await page.request.post('/confirm-email', { form: { t: token } })).status()).toBe(200);
      let typed = '';
      const until = Date.now() + 15_000;
      let after = 0; // words typed once the message is up
      while (after < 15 && Date.now() < until) {
        await page.keyboard.type('word ', { delay: 20 });
        typed += 'word ';
        if (await page.locator('#toast').isVisible()) after += 1;
      }
      expect(after, 'the failure came while typing').toBe(15);
      await expect(cv).toBeFocused();
      await expect(cv).toHaveValue(typed);
      await expect(page.locator('#emailModal')).toBeHidden();
      await expect(page.locator('#toastMessage')).toHaveText(what === 'is refused' ? NOT_SENT : NOT_CONFIRMED);
      expect(sends).toBe(1);
    });
  }

  // Send is pressed and the box closed before the answer comes.
  const closeWhileSending = async (page: Page, address: string, mode: 'lost' | 'down') => {
    await page.request.post(`/__user-check/resend/${mode}`);
    await page.route(isRoute, async (route) => {
      await new Promise((done) => setTimeout(done, 700));
      await route.continue();
    }, { times: 1 });
    // Typing in the field ends an earlier try, so leave it alone when it already has the address.
    if ((await page.locator('#emailInput').inputValue()) !== address) await page.locator('#emailInput').fill(address);
    await page.locator('#sendEmailBtn').click();
    await page.locator('#closeModal').click();
    await expect(page.locator('#toastMessage')).toHaveText(mode === 'down' ? NOT_SENT : NOT_CONFIRMED);
    await page.request.post('/__user-check/resend/ok');
  };
  const newerScan = async (page: Page) => {
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
  };

  test('an address the visitor turned down does not come back', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    await scanPasted(page);
    await page.locator('#emailReportBtn').click();
    await closeWhileSending(page, `mistyped.${test.info().project.name}@example.com`, 'lost');
    await page.locator('#emailReportBtn').click();
    await page.locator('#emailChangeBtn').click();
    await expect(page.locator('#toast')).toBeHidden();
    await page.locator('#cancelModal').click();
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailInput')).toHaveValue('');
    await expect(page.locator('#emailSendError')).toBeHidden();
  });

  test('a message about a report names the earlier scan once a newer one finishes', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `newertry.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await page.locator('#emailReportBtn').click();
    await closeWhileSending(page, address, 'down');
    await newerScan(page);
    await expect(page.locator('#toastMessage')).toHaveText('The report from your earlier scan was not sent. To get it, run that scan again.');
    await expect(page.locator('#toastClose')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailInput')).toHaveValue('');
    await expect(page.locator('#emailSendError')).toBeHidden(); // it is not about this report
  });

  test('a second try that is refused while the box is closed says so, not only that the first may have gone', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `second.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await page.request.post('/__user-check/resend/lost');
    await askForReport(page, address);
    await expect(page.locator('#emailSendError')).toHaveText(NOT_CONFIRMED);
    await closeWhileSending(page, address, 'down');
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailSendError')).toHaveText(NOT_SENT);
    await page.locator('#closeModal').click();
    // The first link still works.
    await pressConfirm(page, address);
    await expect(page.locator('#toastMessage')).toHaveText(`Report sent to ${address}!`, { timeout: 20_000 });
  });

  test('"Email the newest instead" still says why the newest did not go', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `why.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, `first.${address}`);
    await expect(page.locator('#emailWaitText')).toContainText(address);
    await page.locator('#closeModal').click();
    await newerScan(page);
    await page.locator('#emailReportBtn').click();
    await page.getByRole('button', { name: 'Email the newest instead' }).click();
    await closeWhileSending(page, address, 'down');
    await page.locator('#emailReportBtn').click();
    await page.getByRole('button', { name: 'Email the newest instead' }).click();
    await expect(page.locator('#emailSendError')).toBeVisible();
    await expect(page.locator('#emailSendError')).toHaveText(NOT_SENT);
    await expect(page.locator('#emailInput')).toHaveValue(address);
  });

  test('a message that arrives above a phone keyboard leaves the field in view', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `keys.${test.info().project.name}@example.com`;
    await page.setViewportSize({ width: 375, height: 667 });
    await scanPasted(page);
    await askForReport(page, address);
    await expect(page.locator('#emailWaitText')).toContainText(address);
    await page.locator('#closeModal').click();
    await newerScan(page);
    await page.locator('#emailReportBtn').click();
    await page.getByRole('button', { name: 'Email the newest instead' }).click();
    await page.setViewportSize({ width: 375, height: 300 }); // the keyboard is up
    await page.locator('#emailInput').pressSequentially('sam');
    await page.request.post('/__user-check/resend/down');
    const token = /confirm-email\?t=([^\s"&]+)/.exec((await outboxFor(page, address)).at(-1).text)?.[1] ?? '';
    await page.request.post('/confirm-email', { form: { t: token } });
    await expect(page.locator('#toastClose')).toBeVisible({ timeout: 20_000 });
    await expect(page.locator('#emailInput')).toBeFocused();
    expect((await coveredInBox(page)).filter((id) => id !== 'closeModal')).toEqual([]);
    // And when the keyboard comes up after the message.
    await page.setViewportSize({ width: 375, height: 667 });
    await expect.poll(() => coveredInBox(page)).toEqual([]);
    await page.setViewportSize({ width: 375, height: 300 });
    await expect.poll(async () => (await coveredInBox(page)).filter((id) => id !== 'closeModal')).toEqual([]);
  });

  for (const mode of ['lost', 'down'] as const) {
    test(`focus moved to Cancel while a send is ${mode === 'lost' ? 'lost' : 'refused'} stays there`, async ({ page, guard }) => {
      guard.allowConsole.push(/status of 500/);
      await scanPasted(page);
      await page.request.post(`/__user-check/resend/${mode}`);
      let sends = 0;
      let release = () => {};
      const held = new Promise<void>((done) => { release = done; });
      await page.route(isRoute, async (route) => { sends += 1; await held; await route.continue(); });
      await askForReport(page, `cancel.${mode}.${test.info().project.name}@example.com`);
      await expect.poll(() => sends).toBe(1);
      const cancel = page.locator('#cancelModal');
      for (let i = 0; i < 8 && !(await cancel.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press('Tab');
      await expect(cancel).toBeFocused();
      release();
      await expect(page.locator('#emailSendError')).toHaveText(mode === 'lost' ? NOT_CONFIRMED : NOT_SENT);
      await expect(page.locator('#sendEmailBtn')).toBeEnabled();
      await expect(cancel).toBeFocused();
      await page.keyboard.press('Space');
      await expect(page.locator('#emailModal')).toBeHidden();
      await page.waitForTimeout(500);
      expect(sends).toBe(1);
    });
  }

  test('a report that fails while the box waits puts focus on the reason, not on Send', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `waiting.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askForReport(page, address);
    await expect(page.locator('#emailWaitText')).toContainText(address);
    await page.request.post('/__user-check/resend/lost');
    let sends = 0;
    page.on('request', (r) => { if (isRoute.test(r.url())) sends += 1; });
    await pressConfirm(page, address);
    await expect(page.locator('#emailSendError')).toBeFocused();
    await expect(page.locator('#emailSendError')).toHaveText(NOT_CONFIRMED);
    await page.keyboard.press('Space');
    await page.keyboard.press('Enter');
    await page.waitForTimeout(1000);
    expect(sends).toBe(1);
  });

  test('a message that arrives while the box is open covers none of it on a short screen', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    for (const size of [{ width: 320, height: 568 }, { width: 375, height: 553 }]) {
      await page.setViewportSize(size);
      const address = `late.${size.width}.${test.info().project.name}@example.com`;
      await scanPasted(page);
      await askForReport(page, address);
      await expect(page.locator('#emailWaitText')).toContainText(address);
      await page.locator('#closeModal').click();
      await page.locator('#rescanUpdatedBtn').click();
      await page.locator('#demoScanBtn').click();
      await expect(page.locator('#exampleNote')).toBeVisible();
      await page.locator('#emailReportBtn').click();
      await page.getByRole('button', { name: 'Email the newest instead' }).click();
      await page.request.post('/__user-check/resend/down');
      await pressConfirm(page, address);
      await expect(page.locator('#toastClose')).toBeVisible({ timeout: 20_000 });
      expect(await coveredInBox(page), `covered at ${size.width} x ${size.height}`).toEqual([]);
      await page.locator('#toastClose').click();
      const top = async () => (await page.locator('#emailModal .modal').boundingBox())!.y;
      await expect.poll(top, 'the box takes the space back').toBeLessThan(20);
      await page.request.post('/__user-check/resend/ok');
      await page.reload();
    }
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
  async function askAndWait(page: Page, address: string) {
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
    await askAndWait(page, address);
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
    await askAndWait(page, address);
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
    await askAndWait(page, address);
    await page.locator('#emailChangeBtn').click();
    await page.locator('#cancelModal').click();
    let asked = 0;
    page.on('request', (r) => { if (r.url().includes('/api/email-report')) asked += 1; });
    await confirmNewest(page, address);
    await page.waitForTimeout(6000); // longer than one 5-second check
    expect(asked, 'the page stopped asking').toBe(0);
    expect((await outbox(page)).filter((m) => /Your ResumeRadar Report/.test(m.subject))).toHaveLength(0);
  });

  test('"Use a different address" still ends the wait if another scan finishes before the link is sent', async ({ page }) => {
    const address = `typo2.${test.info().project.name}@example.com`;
    await scanPasted(page);
    let release = () => {};
    const held = new Promise<void>((done) => { release = done; });
    await page.route('**/api/email-report', async (route) => { await held; await route.continue(); });
    await page.locator('#emailReportBtn').click();
    await page.locator('#emailInput').fill(address);
    await page.locator('#sendEmailBtn').click();
    await page.locator('#closeModal').click(); // while the first request is still on its way
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    release();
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
    await askAndWait(page, address);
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
    await askAndWait(page, address);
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
    await askAndWait(page, address);
    await expect(page.locator('#emailChangeBtn')).toBeVisible();
  });

  test('opening the box while the report is going out cannot send it twice', async ({ page }) => {
    const address = `once.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askAndWait(page, address);
    await page.locator('#closeModal').click();
    let release = () => {};
    const held = new Promise<void>((done) => { release = done; });
    const sending = page.waitForRequest('**/api/email-report', { timeout: 20_000 });
    await page.route('**/api/email-report', async (route) => { await held; await route.continue(); });
    await confirmNewest(page, address);
    await sending;
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailWaitText')).toContainText('Address confirmed. Sending');
    await expect(page.locator('#sendEmailBtn')).toBeHidden();
    release();
    await expect(page.locator('#toast')).toContainText(`Report sent to ${address}!`, { timeout: 20_000 });
    await expect(page.locator('#emailModal')).toBeHidden();
    expect((await outbox(page)).filter((m) => /Your ResumeRadar Report/.test(m.subject))).toHaveLength(1);
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#sendEmailBtn')).toBeVisible(); // and the form is back afterwards
  });

  // The first link arrives but its answer is lost, and then something else happens
  // before the link is pressed. The confirm page has promised a report.
  test('reopening the box while a link is being sent keeps the address, and the report still follows', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `reopen.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await page.request.post('/__user-check/resend/lost');
    let release = () => {};
    const held = new Promise<void>((done) => { release = done; });
    await page.route('**/api/email-report', async (route) => { await held; await route.continue(); });
    await page.locator('#emailReportBtn').click();
    await page.locator('#emailInput').fill(address);
    await page.locator('#sendEmailBtn').click();
    await page.locator('#closeModal').click();
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailInput')).toHaveValue(address);
    await expect(page.locator('#emailInput')).toBeFocused(); // not left on the page behind
    release();
    await expect(page.locator('#emailSendError')).toContainText("We couldn't confirm the email was sent.");
    await page.request.post('/__user-check/resend/ok');
    await confirmNewest(page, address);
    await expect(page.locator('#toastMessage')).toHaveText(`Report sent to ${address}!`, { timeout: 20_000 });
  });

  test('pressing Send while the lost link is confirmed sends one report', async ({ page, guard }) => {
    guard.allowConsole.push(/ERR_CONNECTION_RESET/);
    const address = `pause.${test.info().project.name}@example.com`;
    await scanPasted(page);
    // The first link goes out, but the answer never reaches the page.
    await page.route('**/api/email-report', async (route) => { await route.fetch(); await route.abort('connectionreset'); }, { times: 1 });
    await page.locator('#emailReportBtn').click();
    await page.locator('#emailInput').fill(address);
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailSendError')).toBeVisible();
    const link = (await outbox(page)).find((m) => m.to.includes(address))!;
    await page.request.post('/confirm-email', { form: { t: /confirm-email\?t=([^\s"&]+)/.exec(link.text)![1] } });
    // A slow send, and the visitor comes back to the page while it runs.
    let posts = 0;
    await page.route('**/api/email-report', async (route) => {
      posts += 1;
      await new Promise((done) => setTimeout(done, 7000)); // longer than one 5-second check
      await route.continue();
    });
    await page.locator('#sendEmailBtn').click();
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await expect(page.locator('#toastMessage')).toHaveText(`Report sent to ${address}!`, { timeout: 20_000 });
    await page.waitForTimeout(8000); // time for a second one to arrive
    expect(posts).toBe(1);
    expect((await outbox(page)).filter((m) => /Your ResumeRadar Report/.test(m.subject))).toHaveLength(1);
  });

  test('a second try that is refused does not stop the first link from working', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `again.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await page.request.post('/__user-check/resend/lost');
    await page.locator('#emailReportBtn').click();
    await page.locator('#emailInput').fill(address);
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailSendError')).toContainText("We couldn't confirm the email was sent.");
    await page.request.post('/__user-check/resend/down');
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailSendError')).toContainText("The email wasn't sent.");
    await page.request.post('/__user-check/resend/ok');
    await confirmNewest(page, address);
    await expect(page.locator('#toastMessage')).toHaveText(`Report sent to ${address}!`, { timeout: 20_000 });
    expect((await outbox(page)).filter((m) => /Your ResumeRadar Report/.test(m.subject))).toHaveLength(1);
  });

  test('a lost link for the newest report leaves the earlier request working', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `both.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askAndWait(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    await page.getByRole('button', { name: 'Email the newest instead' }).click();
    await expect(page.locator('#emailSendError')).toBeHidden();
    await page.request.post('/__user-check/resend/lost');
    await page.locator('#emailInput').fill(`other.${address}`);
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailSendError')).toContainText("We couldn't confirm the email was sent.");
    await page.request.post('/__user-check/resend/ok');
    await page.locator('#cancelModal').click();
    await confirmNewest(page, address);
    await expect(page.locator('#toastMessage')).toHaveText(`The report from your earlier scan was sent to ${address}.`, { timeout: 20_000 });
    // And the newest one's link works too.
    await confirmNewest(page, `other.${address}`);
    await expect(page.locator('#toastMessage')).toHaveText(`Report sent to other.${address}!`, { timeout: 20_000 });
  });

  // The first link's answer is lost, then a second try gets no answer at all, from the status check either.
  for (const [when, early] of [['after the connection is back', false], ['before the page has checked again', true]] as const) {
    test(`a second try while offline does not stop the first link from working, confirmed ${when}`, async ({ page, guard }) => {
      guard.allowConsole.push(/status of 500|ERR_INTERNET_DISCONNECTED/);
      const address = `offline.${early}.${test.info().project.name}@example.com`;
      await scanPasted(page);
      await page.request.post('/__user-check/resend/lost');
      await askForReport(page, address);
      await expect(page.locator('#emailSendError')).toHaveText(NOT_CONFIRMED);
      await page.request.post('/__user-check/resend/ok');
      const down = /\/api\/email-report/;
      let [tries, offline] = [0, true];
      await page.route(down, (route) => {
        if (/email-report$/.test(route.request().url())) tries += 1;
        return offline ? route.abort('internetdisconnected') : route.fallback();
      });
      await page.locator('#sendEmailBtn').click();
      await expect.poll(() => tries).toBe(1);
      await expect(page.locator('#sendEmailBtn')).toBeEnabled();
      if (early) await pressConfirm(page, address);
      const checked = page.waitForResponse(/email-report\/status$/);
      offline = false;
      if (!early) {
        await checked;
        await pressConfirm(page, address);
      }
      await expect(page.locator('#toastMessage')).toHaveText(`Report sent to ${address}!`, { timeout: 20_000 });
      await page.waitForTimeout(6000); // past the next check
      expect((await outboxFor(page, address)).map((m) => m.attachments.length)).toEqual([0, 1]);
    });
  }

  test('lost links for two scans both still work', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `two.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await page.request.post('/__user-check/resend/lost');
    await askForReport(page, address);
    await expect(page.locator('#emailSendError')).toHaveText(NOT_CONFIRMED);
    await page.locator('#cancelModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    await page.getByRole('button', { name: 'Email the newest instead' }).click();
    await page.locator('#emailInput').fill(`other.${address}`);
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailSendError')).toBeVisible();
    await expect(page.locator('#emailSendError')).toHaveText(NOT_CONFIRMED);
    await page.request.post('/__user-check/resend/ok');
    await page.locator('#cancelModal').click();
    await confirmNewest(page, address);
    await expect(page.locator('#toastMessage')).toHaveText(`The report from your earlier scan was sent to ${address}.`, { timeout: 20_000 });
    await confirmNewest(page, `other.${address}`);
    await expect(page.locator('#toastMessage')).toHaveText(`Report sent to other.${address}!`, { timeout: 20_000 });
  });

  // A tall phone has room for both, so check the short ones too.
  test('a message that stays is moved clear of the box when the box opens after it', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `under.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askAndWait(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.request.post('/__user-check/resend/down');
    await confirmNewest(page, address);
    await expect(page.locator('#toastClose')).toBeVisible({ timeout: 20_000 });
    for (const size of [{ width: 320, height: 568 }, { width: 375, height: 553 }, page.viewportSize()!]) {
      await page.setViewportSize(size);
      await page.locator('#emailReportBtn').click();
      await expect(page.locator('#emailInput')).toBeFocused();
      expect(await coveredInBox(page), `covered at ${size.width} x ${size.height}`).toEqual([]);
      await page.locator('#cancelModal').click();
    }
  });

  test('the form for the newest report never opens with an earlier error', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `stale.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await page.request.post('/__user-check/resend/lost');
    await page.locator('#emailReportBtn').click();
    await page.locator('#emailInput').fill(address);
    await page.locator('#sendEmailBtn').click();
    await expect(page.locator('#emailSendError')).toBeVisible();
    await page.locator('#cancelModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    await expect(page.locator('#emailWaitText')).toContainText('about your earlier scan');
    await page.getByRole('button', { name: 'Email the newest instead' }).click();
    await expect(page.locator('#emailInput')).toBeVisible();
    await expect(page.locator('#emailSendError')).toBeHidden();
  });

  test('an earlier report that fails while the box is open leaves the buttons clear, and the keyboard reaches its close button', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 500/);
    const address = `over.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askAndWait(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    await page.getByRole('button', { name: 'Email the newest instead' }).click();
    await page.request.post('/__user-check/resend/down');
    await confirmNewest(page, address);
    await expect(page.locator('#toastClose')).toBeVisible({ timeout: 20_000 });
    const box = async (id: string) => (await page.locator(id).boundingBox())!;
    const [toast, cancel] = [await box('#toast'), await box('#cancelModal')];
    expect(toast.y + toast.height).toBeLessThan(cancel.y);
    await checkPage(page, 'email dialog with an earlier report message');
    await page.locator('#sendEmailBtn').focus();
    await page.keyboard.press('Tab');
    await expect(page.locator('#toastClose')).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(page.locator('#closeModal')).toBeFocused();
    await page.keyboard.press('Shift+Tab');
    await expect(page.locator('#toastClose')).toBeFocused();
    await page.keyboard.press('Shift+Tab');
    await expect(page.locator('#sendEmailBtn')).toBeFocused();
    await page.locator('#toastClose').focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#toast')).toBeHidden();
    await expect(page.locator('#emailModal')).toBeVisible();
  });

  test('the sent message shows while the form is on screen', async ({ page }) => {
    const address = `form.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askAndWait(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await expect(page.locator('#results')).toBeHidden();
    await confirmNewest(page, address);
    await expect(page.locator('#toast')).toBeVisible({ timeout: 20_000 });
    await expect(page.locator('#toast')).toContainText(`Report sent to ${address}!`);
  });

  for (const [how, answer, said] of [
    ['is refused', { status: 429, json: { error: 'Too many requests. Please wait a few minutes and try again.' } }, 'The report from your earlier scan was not sent. Too many requests. Please wait a few minutes and try again.'],
    ['may have gone', null, 'We could not confirm that the report from your earlier scan was sent. Check your inbox before running that scan again.'],
    ['Resend refuses', 'down', 'The report from your earlier scan was not sent. To get it, run that scan again.'],
    ['Resend may have sent', 'lost', 'We could not confirm that the report from your earlier scan was sent. Check your inbox before running that scan again.'],
  ] as const) test(`an earlier report that ${how} says so`, async ({ page, guard }) => {
    guard.allowConsole.push(/status of (429|500)|ERR_FAILED/);
    const address = `failed.${how.length}.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askAndWait(page, address);
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    let sends = 0;
    page.on('request', (r) => { if (r.url().endsWith('/api/email-report')) sends += 1; });
    if (typeof answer === 'string') await page.request.post(`/__user-check/resend/${answer}`);
    else await page.route('**/api/email-report', (route) => (answer ? route.fulfill(answer) : route.abort()));
    await confirmNewest(page, address);
    await expect(page.locator('#toastMessage')).toHaveText(said, { timeout: 20_000 });
    // It stays until it is closed, because the visitor may still be in their inbox.
    await page.waitForTimeout(6000); // longer than a passing message, and than one 5-second check
    await expect(page.locator('#toastMessage')).toBeVisible();
    expect(sends, 'the page never tries again by itself').toBe(1);
    await checkPage(page, `earlier report ${how}`);
    await page.locator('#emailReportBtn').focus();
    await page.locator('#toastClose').focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#toast')).toBeHidden();
    await expect(page.locator('#toastLive')).toBeEmpty();
    await expect(page.locator('#emailReportBtn')).toBeFocused();
    await page.locator('#copyReportBtn').click();
    await expect(page.locator('#toast')).toBeVisible();
    await expect(page.locator('#toastClose')).toBeHidden(); // a passing message has nothing to close
  });

  test('an older confirm link points to the newest email', async ({ page }) => {
    const address = `older.${test.info().project.name}@example.com`;
    const send = async () => {
      await page.locator('#emailInput').fill(address);
      await page.locator('#sendEmailBtn').click();
      await expect(page.locator('#emailWaitText')).toContainText(`We've sent a confirmation link to ${address}`);
    };
    await scanPasted(page);
    await page.locator('#emailReportBtn').click();
    await send();
    await page.locator('#closeModal').click();
    await page.locator('#rescanUpdatedBtn').click();
    await page.locator('#demoScanBtn').click();
    await expect(page.locator('#exampleNote')).toBeVisible();
    await page.locator('#emailReportBtn').click();
    await page.getByRole('button', { name: 'Email the newest instead' }).click();
    await send();

    const mine = async (subject: RegExp) => (await outbox(page)).filter((m) => m.to.includes(address) && subject.test(m.subject));
    const links = await mine(/Confirm/);
    expect(links).toHaveLength(2);
    const older = await page.context().newPage();
    await older.goto(`/confirm-email?t=${/confirm-email\?t=([^\s"&]+)/.exec(links[0].text)?.[1]}`);
    await expect(older.locator('main')).toContainText('If you asked more than once from the same page, use the link in the newest email.');
    await expect(older.locator('main')).toContainText("if it's still waiting for this link");
    await checkPage(older, 'confirm page before the press');
    await older.getByRole('button').click();
    await expect(older.locator('main')).toContainText('If you asked again from the same page, press the link in the newest email instead.');
    await checkPage(older, 'confirm page after the press');
    await older.close();
    await page.bringToFront();
    await page.waitForTimeout(6000); // longer than one 5-second check
    expect(await mine(/Your ResumeRadar Report/), 'the older link sends nothing').toHaveLength(0);

    await confirmNewest(page, address);
    await expect(page.locator('#toastMessage')).toHaveText(`Report sent to ${address}!`, { timeout: 20_000 });
    expect(await mine(/Your ResumeRadar Report/)).toHaveLength(1);
  });

  test('two tabs can each get their own report, and the confirm page does not say otherwise', async ({ page }) => {
    const address = `tabs.${test.info().project.name}@example.com`;
    const ask = async (tab: Page) => {
      await tab.locator('#emailReportBtn').click();
      await tab.locator('#emailInput').fill(address);
      await tab.locator('#sendEmailBtn').click();
      await expect(tab.locator('#emailWaitText')).toContainText(`We've sent a confirmation link to ${address}`);
    };
    await scanPasted(page);
    await ask(page);
    const second = await page.context().newPage();
    await second.goto('/');
    await second.locator('#demoScanBtn').click();
    await expect(second.locator('#exampleNote')).toBeVisible();
    await ask(second);

    const mine = async (subject: RegExp) => (await outbox(page)).filter((m) => m.to.includes(address) && subject.test(m.subject));
    const links = await mine(/Confirm/);
    expect(links).toHaveLength(2);
    for (const [i, tab] of [page, second].entries()) {
      const link = await page.context().newPage();
      await link.goto(`/confirm-email?t=${/confirm-email\?t=([^\s"&]+)/.exec(links[i].text)?.[1]}`);
      await expect(link.locator('main')).toContainText('If you asked more than once from the same page');
      await link.getByRole('button').click();
      await expect(link.locator('main')).toContainText('If you asked again from the same page');
      await link.close();
      await tab.bringToFront();
      await expect(tab.locator('#toastMessage')).toHaveText(`Report sent to ${address}!`, { timeout: 20_000 });
      expect(await mine(/Your ResumeRadar Report/)).toHaveLength(i + 1);
    }
  });

  // The confirm page can't know whether the scan page is still waiting, so it must not promise a report.
  for (const [how, giveUp] of [
    ['the request was cancelled', async (page: Page) => {
      await page.locator('#closeModal').click();
      await page.locator('#rescanUpdatedBtn').click();
      await page.locator('#demoScanBtn').click();
      await expect(page.locator('#exampleNote')).toBeVisible();
      await page.locator('#emailReportBtn').click();
      await page.getByRole('button', { name: 'Cancel request' }).click();
    }],
    ['another address was wanted', async (page: Page) => { await page.locator('#emailChangeBtn').click(); }],
    ['the page was reloaded', async (page: Page) => { await page.reload(); }],
  ] as [string, (page: Page) => Promise<unknown>][]) {
    test(`the confirm page promises no report when ${how}`, async ({ page }) => {
      const address = `gone.${how.replace(/ /g, '-')}.${test.info().project.name}@example.com`;
      await scanPasted(page);
      await page.locator('#emailReportBtn').click();
      await page.locator('#emailInput').fill(address);
      await page.locator('#sendEmailBtn').click();
      await expect(page.locator('#emailWaitText')).toContainText(`We've sent a confirmation link to ${address}`);
      await giveUp(page);

      const mine = async (subject: RegExp) => (await outbox(page)).filter((m) => m.to.includes(address) && subject.test(m.subject));
      const link = await page.context().newPage();
      await link.goto(`/confirm-email?t=${/confirm-email\?t=([^\s"&]+)/.exec((await mine(/Confirm/))[0].text)?.[1]}`);
      await expect(link.locator('main')).toContainText("if it's still waiting for this link");
      await expect(link.getByRole('button')).toHaveText('Confirm my address');
      await link.getByRole('button').click();
      await expect(link.locator('main')).toContainText("If it's still waiting for this link, it will send your report within a few seconds.");
      await expect(link.locator('main')).toContainText('If no report arrives, ask for it again.');
      await expect(link.locator('main')).not.toContainText('Your report will');
      await link.close();
      await page.bringToFront();
      await page.waitForTimeout(6000); // longer than one 5-second check
      expect(await mine(/Your ResumeRadar Report/), 'no report').toHaveLength(0);
    });
  }

  test('the newest report can be emailed instead of an earlier one', async ({ page }) => {
    const address = `newer.${test.info().project.name}@example.com`;
    await scanPasted(page);
    await askAndWait(page, address);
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
    // The note promising a comparison goes with it: the next scan has none until Rescan is pressed.
    await expect(page.locator('#rescanHint')).toBeHidden();
    await expect(page.locator('#historyList .history-entry')).toHaveCount(2);
    // Dates are written one way: "28 Dec 2026, 10:47".
    await expect(page.locator('#historyList .history-entry').first()).toContainText(/\d{1,2} [A-Z][a-z]{2} \d{4}, \d\d:\d\d/);
    await checkPage(page, 'rescan comparison');
    await page.locator('#clearHistoryBtn').click();
    await expect(page.locator('#scanHistoryCard')).toBeHidden();
    // The card going away is the message; only a screen reader is told in words.
    await expect(page.locator('#toastLive')).toHaveText('Scan history cleared');
    await expect(page.locator('#toast')).toBeHidden();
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
    await expect(page.locator('#toastMessage')).toHaveText('Sign-up received. If you’re new to Shola’s Tech Notes, check your inbox for an email.');
    await expect(card).toBeHidden();
    expect((await (await page.request.get('/__user-check/beehiiv')).json()).map((c: any) => c.email)).toEqual([address]);
    expect(await page.evaluate(() => localStorage.getItem('resumeradar_subscribed'))).toBe('true');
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
      // The scan came back, so the message must not blame the visitor's connection (#143).
      await expect(page.locator('#errorMessage')).toContainText('this page could not show the report');
      await expect(page.locator('#errorMessage')).not.toContainText('connection');
      await expect(page.locator('#results')).toBeHidden();
    };
    // The server no longer sends these shapes (see "Broken AI replies"), so they are
    // put into its answer here: each one stops the page drawing the report part-way.
    for (odd of [{ strengths: 'Good with data' }, { keyword_suggestions: [null] }, { cover_letter_points: 'Knows SQL' }, { quick_wins: [7] }]) {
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
  test('the bar at the bottom never hides Send comment from the keyboard', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 667 });
    await scanPasted(page);
    await page.locator('#feedbackNo').focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#feedbackComment')).toBeFocused();
    // Put the button at the very bottom of the window, behind the bar. The browser
    // counts it as on screen there, so without scroll padding it would not move it.
    const send = page.locator('#feedbackSend');
    await send.evaluate((el) =>
      window.scrollBy({ top: el.getBoundingClientRect().bottom - window.innerHeight, behavior: 'instant' }),
    );
    await page.keyboard.press('Tab');
    await expect(send).toBeFocused();
    await expect(page.locator('#stickyCta')).toBeVisible();
    // How far the button reaches below the top of the bar, once scrolling ends.
    await expect
      .poll(async () => {
        const box = (await send.boundingBox())!;
        return box.y + box.height - (await page.locator('#stickyCta').boundingBox())!.y;
      })
      .toBeLessThanOrEqual(0);
  });

  for (const outcome of ['empty', 'failed', 'sent'] as const) {
    test(`small screen: the message is on screen after Send comment (${outcome})`, async ({ page, guard }) => {
      await page.setViewportSize({ width: 320, height: 568 });
      if (outcome === 'failed') {
        guard.allowConsole.push(/status of 503/);
        await page.route('**/api/feedback', (route) => route.fulfill({ status: 503, body: '{}' }));
      }
      await scanPasted(page);
      // Not every browser holds its place when the form closes, as Chromium does.
      await page.addStyleTag({ content: '* { overflow-anchor: none !important; }' });
      await page.locator('#feedbackYes').click();
      if (outcome !== 'empty') await page.locator('#feedbackComment').fill('Clear and quick.');
      // Put the button just above the bar, where the message is off the top.
      const send = page.locator('#feedbackSend');
      // The bar shows only after the scroll event that follows the click.
      await expect(page.locator('#stickyCta')).toBeVisible();
      const barTop = (await page.locator('#stickyCta').boundingBox())!.y;
      await send.evaluate((el, top) => {
        el.focus({ preventScroll: true });
        window.scrollBy({ top: el.getBoundingClientRect().bottom - top, behavior: 'instant' });
      }, barTop);
      await page.keyboard.press('Enter');
      const status = page.locator('#feedbackStatus');
      await expect(status).toHaveText({ empty: /Write a comment first/, failed: /could not send/, sent: /has been sent/ }[outcome]);
      // toBeVisible() passes for text scrolled out of view, so check where it is.
      await expect(status).toBeInViewport({ ratio: 1 });
      if (outcome === 'empty') await expect(page.locator('#feedbackComment')).toBeInViewport({ ratio: 1 });
    });
  }

  test('a slow reply does not move the page once the visitor has scrolled away', async ({ page, guard }) => {
    guard.allowConsole.push(/status of 503/);
    await page.setViewportSize({ width: 320, height: 568 });
    let reply = () => {};
    const held = new Promise<void>((resolve) => (reply = resolve));
    await page.route('**/api/feedback', async (route) => {
      await held;
      await route.fulfill({ status: 503, body: '{}' });
    });
    await scanPasted(page);
    await page.locator('#feedbackYes').click();
    await page.locator('#feedbackComment').fill('Clear and quick.');
    await page.locator('#feedbackSend').click();
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
    reply();
    await expect(page.locator('#feedbackStatus')).toHaveText(/could not send/);
    await page.waitForTimeout(500); // long enough for a smooth scroll to have started
    expect(await page.evaluate(() => window.scrollY)).toBe(0);
  });

  test('vote yes and send a comment', async ({ page }) => {
    await scanPasted(page);
    await page.locator('#feedbackYes').scrollIntoViewIfNeeded();
    await page.locator('#feedbackYes').click();
    await expect(page.locator('#feedbackForm')).toBeVisible();
    // The note must be seen before typing starts, and read out with the box.
    const comment = page.locator('#feedbackComment');
    const note = page.getByText('Please leave out names, contact details and anything from your CV.', { exact: true });
    await expect(note).toBeVisible();
    await expect(comment).toHaveAccessibleDescription(/^Please leave out names, contact details/);
    const noteBox = (await note.boundingBox())!;
    expect(noteBox.y + noteBox.height).toBeLessThanOrEqual((await comment.boundingBox())!.y);
    await checkPage(page, 'feedback comment form');
    await comment.fill('Clear and quick, thanks.');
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

  test('a cut-off AI reply: both steps show what came through and name the rest', async ({ page }) => {
    const cutOff = async (reply: object, at: string) => {
      const text = JSON.stringify(reply);
      await page.request.post('/__user-check/ai-reply', { data: { text: text.slice(0, text.indexOf(at)), stop_reason: 'max_tokens' } });
    };
    await enterClinic(page);
    await page.locator('#jobDescription').fill(fixtures.job_description);
    await page.locator('#resumeText').fill(fixtures.cv_text);
    await cutOff(fixtures.fake_ai.scan, 'Mention stakeholders');
    await page.locator('#scanBtn').click();
    await expect(page.locator('#winsList')).toHaveText('Add Tableau if you have used it');
    await expect(page.locator('#aiNote')).toContainText('did not come through: some of the quick wins.');
    await cutOff(fixtures.fake_ai.clinic_rewrite, 'Wrote SQL');
    await page.locator('#rewriteBtn').click();
    await expect(page.locator('#rewrite')).toContainText('Built Power BI dashboards');
    await expect(page.locator('#rewriteStatus')).toContainText('missing from this version: experience, education.');
    await expect(page.locator('#rewriteStatus')).toContainText('Check every line is true');
    await checkPage(page, 'clinic cut-off reply');
    // A long CV with more jobs than fit: the page names the jobs and where reading stopped.
    const [job] = fixtures.fake_ai.clinic_rewrite.experience;
    const experience = Array.from({ length: 10 }, (_, i) => ({ ...job, heading: `Analyst ${i + 1}, Example Ltd` }));
    await page.locator('#resumeText').fill(fixtures.cv_text + '\nKept weekly stock records for the shop.'.repeat(200));
    await page.request.post('/__user-check/ai-reply', { data: { text: JSON.stringify(fixtures.fake_ai.scan), stop_reason: 'end_turn' } });
    await page.locator('#scanBtn').click();
    await expect(page.locator('#rewriteBtn')).toBeEnabled();
    await expect(page.locator('#aiNote')).toHaveText(/Your CV is long, so the AI only read about the first \d\d% of it\./);
    await page.request.post('/__user-check/ai-reply', { data: { text: JSON.stringify({ ...fixtures.fake_ai.clinic_rewrite, experience }), stop_reason: 'end_turn' } });
    await page.locator('#rewriteBtn').click();
    await expect(page.locator('#rewriteStatus')).toContainText('There was no room for: Analyst 9, Example Ltd; Analyst 10, Example Ltd.');
    await expect(page.locator('#rewriteStatus')).toContainText('stock records for the shop”.');
    await page.locator('#rewriteStatus').scrollIntoViewIfNeeded();
    await checkPage(page, 'clinic jobs left out');
  });

  test('an answer that is not ours never blames the connection', async ({ page, guard }) => {
    guard.allowConsole.push(/Failed to load resource/);
    for (const status of [502, 200]) {
      const html = { status, contentType: 'text/html', body: '<html><body>Bad gateway</body></html>' };
      await page.context().clearCookies();
      await page.route('**/api/clinic/enter', (route) => route.fulfill(html));
      await page.goto('/clinic');
      await page.locator('#clinicCode').fill(fixtures.clinic_code);
      await page.locator('#codeBtn').click();
      await expect(page.locator('#codeError')).toHaveText('Your code could not be checked. Please try again.');
      await page.unroute('**/api/clinic/enter');
      await enterClinic(page);
      await page.locator('#jobDescription').fill(fixtures.job_description);
      await page.locator('#resumeText').fill(fixtures.cv_text);
      await page.route('**/api/clinic/scan', (route) => route.fulfill(html));
      await page.locator('#scanBtn').click();
      await expect(page.locator('#scanErrorText')).toHaveText('Your CV could not be checked. Please try again.');
      await page.unroute('**/api/clinic/scan');
      await page.locator('#retryBtn').click();
      await expect(page.locator('#rewriteBtn')).toBeVisible();
      await page.route('**/api/clinic/rewrite', (route) => route.fulfill(html));
      await page.locator('#rewriteBtn').click();
      await expect(page.locator('#rewriteStatus')).toHaveText('The Canva-ready version could not be made. Please try again.');
      await page.unroute('**/api/clinic/rewrite');
    }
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
    await expect(page.locator('#toastMessage')).toContainText('Sign-up received');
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

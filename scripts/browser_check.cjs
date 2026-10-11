// 本机验收浏览器：登录令牌只在内存使用，报告和日志不记录它。
const fs = require('fs');
const path = require('path');
const os = require('os');
const { chromium } = require('playwright');
const home = process.env.NEWS_STUDIO_HOME || path.join(os.homedir(), 'AICompanies', 'ai-news-studio');
const config = JSON.parse(fs.readFileSync(path.join(home, 'company.json'), 'utf8'));
const token = fs.readFileSync(path.join(home, 'runtime', 'owner.token'), 'utf8').trim();
(async () => {
  // 使用独立临时浏览器资料；优先本机Chrome的H.264解码器，不接触个人浏览器登录。
  const nativeChrome = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
  const browser = await chromium.launch({ headless: true, ...(fs.existsSync(nativeChrome) ? { executablePath: nativeChrome } : {}) });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on('pageerror', e => errors.push(e.name));
    await page.goto(`http://127.0.0.1:${config.port}/login?token=${encodeURIComponent(token)}`);
    await page.waitForFunction(() => document.querySelectorAll('.employee').length === 9);
    await page.locator('video').first().waitFor();
    const video = await page.locator('video').first().evaluate(async v => {
      v.muted = true;
      await v.play();
      await new Promise(resolve => setTimeout(resolve, 1600));
      const result = { duration: v.duration, width: v.videoWidth, height: v.videoHeight, currentTime: v.currentTime, playbackAdvanced: v.currentTime > 0.5, error: v.error?.code || null };
      v.pause();
      return result;
    });
    await page.screenshot({ path: path.join(home, 'data', 'qa-portal.png'), fullPage: true });
    const report = { browser: fs.existsSync(nativeChrome) ? 'installed Chrome, temporary profile' : 'Playwright Chromium', employees: await page.locator('.employee').count(), tasks: await page.locator('.task').count(), visibleDiscussionRecords: await page.locator('.log').count(), chineseTitle: await page.title(), pageErrors: errors, video };
    await page.goto(`http://127.0.0.1:${config.paperclip_port}`);
    await page.waitForTimeout(2000);
    report.paperclipUiLoaded = (await page.locator('body').innerText()).includes('AI 资讯媒体公司');
    await page.screenshot({ path: path.join(home, 'data', 'qa-paperclip.png'), fullPage: true });
    report.passed = report.employees === 9 && report.tasks >= 14 && report.visibleDiscussionRecords >= 2 && video.playbackAdvanced && !video.error && !errors.length && report.paperclipUiLoaded;
    fs.writeFileSync(path.join(home, 'data', 'browser-verification.json'), JSON.stringify(report, null, 2));
    process.stdout.write(JSON.stringify(report) + '\n');
    if (!report.passed) process.exitCode = 1;
  } finally {
    await browser.close();
  }
})().catch(e => { process.stderr.write(String(e.message).split(token).join('[REDACTED]') + '\n'); process.exitCode = 1; });

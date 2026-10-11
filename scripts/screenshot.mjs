import {chromium} from 'playwright';
import fs from 'node:fs/promises';
const [url,out]=process.argv.slice(2);
const u=new URL(url);
if(u.protocol!=='https:' || !['github.com','huggingface.co'].includes(u.hostname)) throw new Error('只允许公开官方素材来源');
const browser=await chromium.launch({headless:true});
try {
 const context=await browser.newContext({viewport:{width:1440,height:1000},deviceScaleFactor:1});
 const page=await context.newPage();
 await page.goto(url,{waitUntil:'domcontentloaded',timeout:60000});
 await page.screenshot({path:out,fullPage:false});
 await fs.writeFile(out+'.json',JSON.stringify({source_url:url,captured_at:new Date().toISOString(),position:'网页顶部1440x1000视口',rights:'internal_review_only;公开发布需要权利审阅'},null,2));
} finally {await browser.close();}

const {chromium} = require(process.env.AUDIO_TEST_PLAYWRIGHT || 'playwright');
const fs=require('node:fs');
const assert=require('node:assert/strict');
(async()=>{
  const base=process.env.AUDIO_TEST_URL;
  const source=require('node:path').join(process.env.AUDIO_TEST_DATA,'exact-100mb.wav');
  assert.equal(fs.statSync(source).size,100_000_000);
  const browser=await chromium.launch({headless:true,channel:'msedge'});
  try {
    const page=await browser.newPage();
    await page.goto(base);
    const operations=page.locator('#operation');
    const file=page.locator('#media-file');
    const submit=page.locator('#submit-button');
    const error=page.locator('#error');
    async function post(route){
      assert.equal(await submit.isEnabled(),true);
      assert.equal(await error.isHidden(),true);
      const pending=page.waitForResponse(r=>new URL(r.url()).pathname===route&&r.request().method()==='POST',{timeout:130000});
      await submit.click();
      const response=await pending;
      return {http:response.status(),body:await response.json()};
    }
    await operations.selectOption('detect');
    await file.setInputFiles(source);
    console.log('Browser accepted',await file.evaluate(el=>el.files[0].size));
    const detect=await post('/detect');
    console.log('Original detect',JSON.stringify(detect));
    assert.equal(detect.http,200);
    assert.equal(detect.body.detected,false);
    await operations.selectOption('embed');
    const embed=await post('/watermark-jobs');
    console.log('Embed',JSON.stringify(embed));
    assert.equal(embed.http,202);
    await page.waitForFunction(()=>!document.querySelector('#download-link').hidden||!document.querySelector('#error').hidden,undefined,{timeout:620000});
    const state=await page.request.get(base+'/watermark-jobs/'+embed.body.id);
    const job=await state.json();
    console.log('Final job',JSON.stringify(job));
    assert.equal(job.status,'completed');
    const pending=page.waitForEvent('download');
    await page.locator('#download-link').click();
    const download=await pending;
    const resultPath=await download.path();
    const bytes=fs.statSync(resultPath).size;
    await operations.selectOption('detect');
    await file.setInputFiles({name:'watermarked.wav',mimeType:'audio/wav',buffer:fs.readFileSync(resultPath)});
    assert.equal(await submit.isEnabled(),true);
    const redetect=await page.evaluate(async()=>{
      const form=new FormData();
      form.append('file',document.querySelector('#media-file').files[0]);
      const response=await fetch('/detect',{method:'POST',body:form});
      return {http:response.status,body:await response.json()};
    });
    console.log('Downloaded and redetected',JSON.stringify({bytes,...redetect}));
    assert.equal(redetect.http,200);
    assert.equal(redetect.body.detected,true);
    const result={input_bytes:fs.statSync(source).size,browser_accepted:true,detect,embed,job,downloaded_bytes:bytes,redetect};
    fs.writeFileSync(require('node:path').join(process.env.AUDIO_TEST_RESULTS,'exact-100mb.json'), JSON.stringify(result,null,2)+'\n');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});



import asyncio,os
from playwright.async_api import async_playwright
px=None
async def main():
  os.makedirs('shots',exist_ok=True)
  from PIL import Image; Image.new('RGB',(64,64),'red').save('/tmp/a.jpg'); open('/tmp/big.mp4','wb').write(os.urandom(3000000))
  async with async_playwright() as p:
    kw=dict(args=['--no-sandbox','--ignore-certificate-errors','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream'])
    if px: kw['proxy']={'server':px,'bypass':'localhost,127.0.0.1'}
    b=await p.chromium.launch(**kw)
    logs=[]
    ctx=await b.new_context(ignore_https_errors=True,viewport={'width':1280,'height':800})
    pc=await ctx.new_page()
    pc.on('console',lambda m:logs.append('PC:'+m.text)); pc.on('pageerror',lambda e:logs.append('PCERR:'+str(e)))
    await pc.goto(os.environ.get('BASE','http://localhost:9400/app.html'))
    await pc.wait_for_timeout(3000); print('PC LOGS', logs[:20])
    await pc.wait_for_function("document.querySelector('#pcStatus').textContent.includes('מוכן')",timeout=25000)
    code=await pc.text_content('#code'); print('code',code)
    ctx2=await b.new_context(ignore_https_errors=True,viewport={'width':390,'height':844},is_mobile=True,has_touch=True,user_agent='Mozilla/5.0 (Linux; Android 14) Mobile Chrome/130',permissions=['camera','microphone'])
    ph=await ctx2.new_page()
    ph.on('console',lambda m:logs.append('PH:'+m.text)); ph.on('pageerror',lambda e:logs.append('PHERR:'+str(e)))
    await ph.goto(os.environ.get('BASE','http://localhost:9400/app.html')+'#join='+code)
    await ph.wait_for_selector('#phApp:not(.hidden)',timeout=25000); print('phone connected')
    await ph.set_input_files('#pick',['/tmp/a.jpg','/tmp/big.mp4'])
    await pc.wait_for_function("PC.items.filter(i=>!i.pending).length===2",timeout=60000)
    sizes=await pc.evaluate("PC.items.map(i=>[i.name,i.blob.size])"); print('received',sizes)
    await pc.wait_for_timeout(500)
    print('stage on',await pc.eval_on_selector('#stage','e=>e.classList.contains("on")'),'showing',await pc.text_content('#stName'))
    await ph.screenshot(path='shots/ph.png')
    await ph.click('#remote >> text=⏮'); await pc.wait_for_timeout(700); print('after prev:',await pc.text_content('#stName'))
    await ph.click('#remote >> text=✕'); await pc.wait_for_timeout(700); print('stage after close',await pc.eval_on_selector('#stage','e=>e.classList.contains("on")'))
    await ph.click('#liveCam'); await pc.wait_for_timeout(4000)
    print('live:',await pc.text_content('#stName'), await pc.evaluate("!!document.querySelector('#media video')&&!!document.querySelector('#media video').srcObject"))
    await pc.screenshot(path='shots/pclive.png')
    await ph.click('#liveStop'); await pc.wait_for_timeout(1000); print('stage after stop',await pc.eval_on_selector('#stage','e=>e.classList.contains("on")'))
    await pc.screenshot(path='shots/pc.png')
    print('\n'.join(logs)[:3000])
    assert len(sizes)==2 and sizes[1][1]==3000000, sizes
    print('ALL TESTS PASSED')
    await b.close()
asyncio.run(main())

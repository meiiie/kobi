"""Play the AVE manifest at 1x in the packaged KoBi UI. Save journal, toasts and face probes."""
import argparse
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright


OBSERVE = """() => {
  const v = document.querySelector('#video'), toast = document.querySelector('#toast');
  const stats = window.kobiTest = {calls:{}, failures:{}, notices:[], faces:[], probes:[],
    rates:[], duration:null, decoded:null, dropped:null};
  v.addEventListener('loadedmetadata', () => { if(Number.isFinite(v.duration)) stats.duration=v.duration; });
  v.addEventListener('playing', () => stats.rates.push(v.playbackRate));
  v.addEventListener('ended', () => {
    const q=v.getVideoPlaybackQuality(); stats.decoded=q.totalVideoFrames; stats.dropped=q.droppedVideoFrames;
  }, {capture:true});
  new MutationObserver(ms => {
    for(const m of ms) if(m.type==='childList') stats.notices.push([v.currentTime,toast.textContent]);
  }).observe(toast,{childList:true});
  const original = window.fetch.bind(window);
  let next=0;
  window.fetch = (url, options) => {
    const promise=original(url, options);
    if(typeof url!=='string' || !url.startsWith('/api/file-')) return promise;
    const kind=url.slice('/api/file-'.length), t=v.currentTime;
    let probe=null;
    if(kind==='face' && next<2 && t>=[2,7][next]) {
      next++;
      const canvas=document.createElement('canvas'); canvas.width=canvas.height=320;
      const ctx=canvas.getContext('2d'), image=ctx.createImageData(320,320);
      const bytes=options.body;
      for(let i=0,j=0;j<bytes.length;i+=4,j+=3){
        image.data[i]=bytes[j]; image.data[i+1]=bytes[j+1]; image.data[i+2]=bytes[j+2]; image.data[i+3]=255;
      }
      ctx.putImageData(image,0,0);
      probe={t, jpeg:canvas.toDataURL('image/jpeg',.94).split(',')[1], boxes:null};
      stats.probes.push(probe);
    }
    promise.then(async r=>{
      if(!r.ok){stats.failures[kind]=(stats.failures[kind]||0)+1;return;}
      stats.calls[kind]=(stats.calls[kind]||0)+1;
      if(kind==='face'){
        const {boxes}=await r.clone().json();
        stats.faces.push([t,boxes.length]);
        if(probe) probe.boxes=boxes;
      }
    }).catch(()=>{});
    return promise;
  };
}"""


def run(folder, base, packaged):
    with urlopen(base+'/api/config') as response:
        config = json.load(response)
    assert config['videoVersion'] in (4, 5, 6, 7, 8) and all(config[k] for k in ('localFiles','cry','beats','pose','face'))
    for module in ('app.mjs','cry-audio.mjs','pose.mjs','pcm-worklet.mjs'):
        with urlopen(base+'/'+module) as r:
            assert r.read() == (packaged/'web'/module).read_bytes(), module
    manifest=json.loads((folder/'manifest.json').read_text())
    output=folder/'runs'
    output.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome')
        for i,row in enumerate(manifest):
            key=row['id']
            path=folder/'clips'/row.get('file',key+'.mp4')
            if hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:
                raise ValueError(key)
            page=browser.new_page()
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            try:
                page.goto(base)
                expect(page.locator('#choose-file')).to_be_visible()
                page.evaluate(OBSERVE)
                start=time.monotonic()
                page.locator('#file').set_input_files(path)
                expect(page.locator('#state')).to_have_text('Đang phát',timeout=12000)
                expect(page.locator('#state')).to_have_text('Đã phát hết',timeout=round(1000*(row.get('duration_hint',10)+20)))
                elapsed=time.monotonic()-start
                stats=page.evaluate('() => window.kobiTest')
                events=[]
                if page.locator('#export-marks').get_attribute('hidden') is None:
                    page.locator('#review summary').click()
                    with page.expect_download() as download:
                        page.locator('#export-marks').click()
                    events=json.loads(Path(download.value.path()).read_text(encoding='utf8'))['events']
                for j,probe in enumerate(stats['probes']):
                    target=output/f'{key}_{j}.jpg'
                    target.write_bytes(base64.b64decode(probe.pop('jpeg')))
                    probe['frame']=target.name
                if errors or not stats['duration'] or set(stats['rates'])!={1} or elapsed+.25<stats['duration']:
                    raise ValueError((errors,stats['duration'],stats['rates'],elapsed))
                channels=('audio','beats','pose','face') if row.get('audio',True) else ('pose','face')
                if min(stats['calls'].get(k,0) for k in channels)<1:
                    raise ValueError(('missing inference',stats['calls']))
                result=dict(**row, **stats, events=events, elapsed=elapsed, chrome=browser.version)
                (output/(key+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=1),encoding='utf8')
                print(i+1,key,row['label'],round(elapsed,2),dict(Counter(e['kind'] for e in events)),flush=True)
            finally:
                page.close()
        browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('base')
    parser.add_argument('packaged',type=Path)
    args=parser.parse_args()
    run(args.folder,args.base.rstrip('/'),args.packaged)

// Lightweight DOM regression checks. This does not replace browser/microphone testing.
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const ids=new Map();
class Element{
 constructor(tag='div'){this.tagName=tag;this.children=[];this.value='';this.checked=false;this.disabled=false;this.textContent='';this.files=[];this.classList={toggle(){},add(){},remove(){}};}
 set id(v){this._id=v;ids.set(v,this)}get id(){return this._id}
 append(...items){this.children.push(...items)}replaceChildren(...items){this.children=[...items]}
 querySelectorAll(tag){return this.children.flatMap(x=>x instanceof Element?[...(x.tagName===tag?[x]:[]),...x.querySelectorAll(tag)]:[])}
 addEventListener(name,fn){this['on'+name]=fn}pause(){}load(){}removeAttribute(name){delete this[name]}scrollIntoView(){}select(){}click(){return this.onclick?.()}
}
for(const match of fs.readFileSync('static/index.html','utf8').matchAll(/id="([^"]+)"/g)){const e=new Element();e.id=match[1]}
ids.get('demo').checked=true;
const steps=[new Element(),new Element(),new Element()];let pending=null,stopCount=0,lastAudioConstraints=null,lastRequest=null;
const track={stop(){stopCount++}};
class FakeRecorder{
 static isTypeSupported(){return true}
 constructor(){this.state='inactive';this.mimeType='audio/webm'}start(){this.state='recording'}stop(){this.state='inactive';this.onstop?.()}
}
const sandbox={console,Blob,AbortController,URL,Date,Map,Set,JSON,encodeURIComponent,setTimeout,clearTimeout,setInterval:()=>1,clearInterval:()=>{},MediaRecorder:FakeRecorder,
 document:{getElementById:id=>ids.get(id),createElement:tag=>new Element(tag),createTextNode:text=>text,querySelectorAll:()=>steps},
 navigator:{mediaDevices:{getUserMedia:async constraints=>{lastAudioConstraints=constraints;return {getTracks:()=>[track]}}},clipboard:{writeText:async()=>{}}},
 window:{MediaRecorder:FakeRecorder,addEventListener(){}},
 fetch:async(url,options)=>{
  lastRequest={url,options};
  if(url==='/api/status')return {json:async()=>({configured:true,auth_required:false,authenticated:true})};
  if(pending)return pending.promise;
  if(url==='/api/transcribe')return {ok:true,json:async()=>({transcript:'화자 A: 문의\n화자 B: 답변',demo:true,warning:'데모'})};
  return {ok:true,json:async()=>({record:{consultation_at:'확인 필요',visit_status:'본인',request:'문의',action:'안내',category:'서류',follow_up:'확인 필요',uncertainties:'없음'},demo:true})};
 }};
vm.createContext(sandbox);vm.runInContext(fs.readFileSync('static/app.js','utf8'),sandbox);
const $=id=>ids.get(id);
(async()=>{
 // Demo explicitly disables real recording and upload.
 assert.equal($('start').disabled,true);assert.equal($('audio').disabled,true);
 // Upload selection and deletion clears File input, preview URL, and linked transcript.
 $('audio').files=[Object.assign(new Blob(['sample']),{name:'sample.m4a'})];$('audio').onchange();
 assert.equal($('clearAudio').disabled,false);assert.equal($('audioPreview').hidden,false);
 $('clearAudio').click();assert.equal($('audio').value,'');assert.equal($('audioPreview').hidden,true);assert.equal($('transcript').value,'');
 // Demo flow and deletion after a generated record.
 await $('transcribe').click();assert.match($('transcript').value,/화자 A/);$('review').checked=true;$('review').onchange();await $('summarize').click();assert.match($('output').value,/민원 요지/);
 $('clearAudio').click();assert.equal($('output').value,'');assert.equal($('download').disabled,true);
 // Delete while a request is pending. A late response must never restore deleted content.
 let resolve;pending={promise:new Promise(r=>resolve=r)};const processing=$('transcribe').click();assert.equal($('reset').disabled,false);$('clearAudio').click();
 resolve({ok:true,json:async()=>({transcript:'古い内容',demo:true,warning:'late'})});await processing;pending=null;
 assert.equal($('transcript').value,'');assert.equal($('transcribe').disabled,false);
 // Failed normalization is shown separately and is not an automatic summary input.
 const originalFetch=sandbox.fetch;
 sandbox.fetch=async()=>({ok:true,json:async()=>({transcript:'',raw_response:'{"unknown":"masked response"}',needs_format_review:true,demo:false,warning:'format review'})});
 await $('transcribe').click();assert.equal($('rawBox').hidden,false);assert.match($('rawResponse').value,/masked response/);assert.equal($('transcript').value,'');
 $('review').checked=true;$('review').onchange();assert.equal($('summarize').disabled,true);
 $('reset').click();assert.equal($('rawResponse').value,'');assert.equal($('rawBox').hidden,true);sandbox.fetch=originalFetch;
 // Delete an active recording releases microphone and recorded chunks.
 $('demo').checked=false;$('demo').onchange();$('browserNoise').checked=true;$('micDevice').value='near-mic';await $('start').click();assert.equal(lastAudioConstraints.audio.deviceId.exact,'near-mic');assert.equal(lastAudioConstraints.audio.noiseSuppression,true);assert.equal(lastAudioConstraints.audio.autoGainControl,false);assert.equal($('stop').disabled,false);$('clearAudio').click();assert.ok(stopCount>0);assert.equal($('stop').disabled,true);assert.equal($('timer').textContent,'00:00');
 // Dedicated ASR plain text must not create a fake speaker from a time of day.
 $('transcript').value='오후 5:30까지 납부하지 않아도 됩니다.';$('transcript').oninput();
 assert.equal($('speakers').querySelectorAll('input').length,0);
 // Keep one recording in memory for a single-request-per-comparison workflow.
 $('keepAudio').checked=true;$('audioProfile').value='original';$('consent').checked=true;
 $('audio').files=[Object.assign(new Blob(['same recording']),{name:'compare.wav'})];$('audio').onchange();
 let requested;
 sandbox.fetch=async(url,options)=>{requested=options;return {ok:true,json:async()=>({transcript:'41개월은 아니에요.',demo:false,review_items:['41개월'],audio_quality:{duration_seconds:1,input_rms_dbfs:-43,gain_db:0,profile:'original',warnings:[]},warning:'검토'})}};
 await $('transcribe').click();assert.equal(requested.headers['X-Audio-Profile'],'original');assert.equal($('audioPreview').hidden,false);assert.match($('reviewItems').textContent,/41개월/);assert.match($('qualityReport').textContent,/original/);
 $('clearAudio').click();assert.equal($('audioPreview').hidden,true);assert.equal($('qualityReport').textContent,'');assert.equal($('reviewItems').textContent,'');
 console.log('PASS: upload removal, generated-result removal, pending-request deletion, microphone constraints/release, plain-text speaker handling, same-audio comparison');
})().catch(e=>{console.error(e);process.exitCode=1});

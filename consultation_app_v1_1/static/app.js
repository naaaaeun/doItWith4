const $ = id => document.getElementById(id);
const labels = {consultation_at:'상담일시',visit_status:'본인 내방 여부',request:'민원 요지',action:'상담 진행 내용',category:'문의 유형',follow_up:'후속 일정',uncertainties:'확인 필요 사항'};
let blob=null,recorder=null,stream=null,chunks=[],tick=null,started=0,busy=false,record=null,transcriptDemo=true,epoch=0,controller=null,previewUrl=null,evidenceRecord={},authRequired=false,authenticated=true,apiConfigured=false;
const say=(text,error=false)=>{$('status').textContent=text;$('status').classList.toggle('error',error)};
const date=new Date();date.setMinutes(date.getMinutes()-date.getTimezoneOffset());$('date').value=date.toISOString().slice(0,16);
async function refreshStatus(){
 try{const r=await fetch('/api/status');const s=await r.json();authRequired=s.auth_required;authenticated=s.authenticated;apiConfigured=s.configured;
 $('apiState').textContent=s.configured?'API 키 설정됨 · 실제 분석은 사용료 발생':'API 키 없음 · 데모만 확인 가능';
 $('authState').textContent=authRequired?(authenticated?(s.access_role==='developer'?'개발자 로그인 · API 횟수 제한 없음, 사용료 발생':'체험 로그인 완료 · 전사·요약 각각 1회 사용'):'실제 분석은 체험 코드 로그인이 필요합니다.'):'개인 PC 실행 · 체험 로그인 없이 사용';
 $('loginForm').hidden=!authRequired;$('logout').hidden=!authenticated||!authRequired;updateButtons();
 }catch{say('서버 연결을 확인해 주세요.',true)}
}
refreshStatus();
$('loginForm').onsubmit=async e=>{e.preventDefault();$('login').disabled=true;try{await readResponse(await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code:$('accessCode').value})}));$('accessCode').value='';await refreshStatus();say('로그인했습니다. 실제 음원 분석을 사용할 수 있습니다.')}catch(e){say(e.message,true)}finally{$('login').disabled=false}};
$('logout').onclick=async()=>{try{await readResponse(await fetch('/api/logout',{method:'POST'}));clearSession(true);await refreshStatus();say('로그아웃하고 화면의 상담 내용을 지웠습니다.')}catch(e){say(e.message,true)}};
function clearResult(){record=null;$('fields').replaceChildren();$('output').value='';$('copy').disabled=$('download').disabled=true;evidenceRecord={};$('evidence').replaceChildren();}
function invalidate(){epoch++;clearResult();$('review').checked=false;updateButtons();}
function updateButtons(){
 const recording=recorder?.state==='recording',demo=$('demo').checked;
 const blocked=!demo&&((authRequired&&!authenticated)||!apiConfigured);
 $('summarize').disabled=blocked||busy||!$('transcript').value.trim()||!$('review').checked;
 $('transcribe').disabled=blocked||busy||recording;$('start').disabled=blocked||busy||recording||demo;
 $('audio').disabled=blocked||busy||recording||demo;$('demo').disabled=busy||recording;
 $('clearAudio').disabled=!(blob||recording||busy||$('transcript').value||record);
 // Deletion stays available while requests are pending.
 $('reset').disabled=false;
 $('transcribe').textContent=demo?'가상 예시 불러오기 →':'전사 시작 →';
 $('modeBanner').classList.toggle('demo',demo);$('modeBanner').textContent=demo?'데모 모드 · 실제 녹음은 분석하지 않습니다. 정해진 가상 예시를 표시합니다.':'실제 분석 모드 · 음성을 외부 API로 전송합니다. 사용료가 발생합니다.';
 $('transcript').readOnly=busy;$('terms').disabled=busy;$('date').disabled=busy;$('review').disabled=busy;$('mask').disabled=busy;
 $('speakers').querySelectorAll('input').forEach(x=>x.disabled=busy);
}
function previewAudio(){
 $('audioPreview').pause();$('audioPreview').removeAttribute('src');$('audioPreview').load();
 if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null}
 $('audioPreview').hidden=!blob;
 if(blob){previewUrl=URL.createObjectURL(blob);$('audioPreview').src=previewUrl;}
}
function releaseAudio(){
 if(recorder){recorder.ondataavailable=null;recorder.onstop=null;if(recorder.state==='recording')recorder.stop();recorder=null;}
 stream?.getTracks().forEach(t=>t.stop());stream=null;clearInterval(tick);tick=null;
 blob=null;chunks=[];$('audio').value='';previewAudio();
 $('timer').textContent='00:00';$('pulse').classList.remove('recording');$('recordState').textContent='녹음 준비';$('stop').disabled=true;$('start').textContent='녹음 시작';$('fileInfo').textContent='선택된 음원 없음';
}
function clearSession(all=false){
 const pending=busy;controller?.abort();controller=null;busy=false;
 releaseAudio();invalidate();$('transcript').value='';$('review').checked=false;
 if(all){$('terms').value='';$('consent').checked=false;}
 speakerControls();document.querySelectorAll('.steps span').forEach((s,i)=>s.classList.toggle('active',i===0));updateButtons();
 say('앱의 음원·전사·초안을 지웠습니다. PC 원본 파일은 유지됩니다.'+(pending?' 이미 전송된 API 요청은 서버에서 완료되거나 과금될 수 있습니다.':''));
}
async function readResponse(response){let data;try{data=await response.json()}catch{throw Error(`응답을 읽지 못했습니다. (HTTP ${response.status})`)}if(response.status===401){authenticated=false;updateButtons();$('authState').textContent='체험 코드로 다시 로그인해 주세요.'}if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:`요청 실패 (HTTP ${response.status})`);return data;}
function speakerControls(){
 const box=$('speakers'),selected=new Map([...box.querySelectorAll('input')].map(x=>[x.value,x.checked]));box.replaceChildren();
 const speakers=[...new Set($('transcript').value.split('\n').map(l=>l.match(/^([^:：]{1,30})[:：]/)?.[1]?.trim()).filter(Boolean))];
 for(const s of speakers){const label=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.value=s;input.checked=selected.get(s)??true;input.onchange=invalidate;label.append(input,document.createTextNode(' '+s));box.append(label)}
 if(!speakers.length)box.textContent='화자 라벨이 없는 텍스트는 전체를 요약합니다.';
}
$('transcript').addEventListener('input',()=>{invalidate();speakerControls()});$('terms').addEventListener('input',invalidate);$('review').onchange=updateButtons;
$('date').addEventListener('input',()=>{if(record){record.consultation_at=$('date').value||'확인 필요';$('field-consultation_at').value=record.consultation_at;buildLine()}});
$('demo').onchange=()=>{clearSession(false);say($('demo').checked?'데모 모드: 가상 예시만 표시합니다. 녹음과 파일 선택은 잠깁니다.':'실제 분석 모드로 변경했습니다. 음원을 다시 준비해 주세요.');updateButtons()};
$('audio').onchange=()=>{blob=$('audio').files[0]||null;invalidate();$('transcript').value='';speakerControls();previewAudio();$('fileInfo').textContent=blob?`${blob.name} · ${(blob.size/1024/1024).toFixed(1)} MB`:'선택된 음원 없음';updateButtons();};
$('clearAudio').onclick=()=>clearSession(false);$('reset').onclick=()=>clearSession(true);
$('start').onclick=async()=>{
 try{
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)throw Error('녹음을 지원하지 않습니다. localhost에서 Chrome/Edge로 접속하거나 음원을 업로드해 주세요.');
  const version=epoch;
  const nextStream=await navigator.mediaDevices.getUserMedia({audio:true});
  if(version!==epoch){nextStream.getTracks().forEach(t=>t.stop());return;}
  releaseAudio();stream=nextStream;
  const mime=['audio/webm;codecs=opus','audio/mp4','audio/ogg;codecs=opus'].find(t=>MediaRecorder.isTypeSupported(t));
  recorder=new MediaRecorder(stream,mime?{mimeType:mime}:{});chunks=[];invalidate();$('transcript').value='';speakerControls();
  recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
  recorder.onstop=()=>{
   blob=new Blob(chunks,{type:recorder.mimeType});chunks=[];stream?.getTracks().forEach(t=>t.stop());stream=null;clearInterval(tick);
   recorder.ondataavailable=null;recorder.onstop=null;recorder=null;
   $('pulse').classList.remove('recording');$('stop').disabled=true;$('recordState').textContent='녹음 완료';$('fileInfo').textContent=`브라우저 녹음 · ${(blob.size/1024/1024).toFixed(1)} MB`;$('start').textContent='다시 녹음';previewAudio();updateButtons();
   if(blob.size>10*1024*1024)return say('10MB를 초과했습니다. 삭제 후 짧게 다시 녹음해 주세요.',true);
   if($('demo').checked)say('데모 모드입니다. 실제 분석은 데모를 해제해 주세요.');
   else if($('consent').checked)$('transcribe').click();
   else say('외부 API 전송 동의 후 전사를 시작해 주세요.');
  };
  recorder.start(1000);started=Date.now();tick=setInterval(()=>{const seconds=Math.floor((Date.now()-started)/1000);$('timer').textContent=`${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}`;if(seconds>=300&&recorder?.state==='recording')recorder.stop()},500);
  $('stop').disabled=false;$('pulse').classList.add('recording');$('recordState').textContent='녹음 중 · 최대 5분';updateButtons();say('상담이 끝나면 상담 완료를 눌러 주세요.');
 }catch(e){stream?.getTracks().forEach(t=>t.stop());say(e.name==='NotAllowedError'?'브라우저 마이크 권한을 허용해 주세요.':e.message,true);updateButtons()}
};
$('stop').onclick=()=>{if(recorder?.state==='recording')recorder.stop()};
$('transcribe').onclick=async()=>{
 if(!$('demo').checked&&authRequired&&!authenticated)return say('체험 코드로 먼저 로그인해 주세요.',true);
 if(!$('demo').checked&&!blob)return say('먼저 녹음하거나 음원을 선택해 주세요.',true);
 if(!$('demo').checked&&!$('consent').checked)return say('음성 외부 전송 동의가 필요합니다.',true);
 if(blob?.size>10*1024*1024)return say('10MB 이하의 음원을 선택해 주세요.',true);
 invalidate();const version=epoch;controller=new AbortController();
 const ext=blob?.name?'.'+blob.name.split('.').pop().toLowerCase():blob?.type.includes('mp4')?'.mp4':blob?.type.includes('ogg')?'.ogg':'.webm';
 const options={method:'POST',signal:controller.signal,headers:{'Content-Type':'application/octet-stream','X-Demo':String($('demo').checked),'X-Consent':String($('consent').checked),'X-Mask-Terms':encodeURIComponent($('terms').value),'X-Audio-Extension':ext},body:$('demo').checked?null:blob};
 busy=true;updateButtons();say('전사 중입니다. 완료까지 기다리거나 삭제 버튼으로 화면에서 취소할 수 있습니다.');
 try{
  const data=await readResponse(await fetch('/api/transcribe',options));if(version!==epoch)return;
  $('transcript').value=data.transcript;transcriptDemo=data.demo;speakerControls();releaseAudio();
  $('fileInfo').textContent='전사 완료 · 앱의 음원 참조 해제됨';say(data.warning);document.querySelectorAll('.steps span')[1].classList.add('active');
 }catch(e){if(version===epoch&&e.name!=='AbortError')say(e.message,true)}
 finally{if(version===epoch){busy=false;controller=null;updateButtons()}}
};
function maskLocal(text){let out=text.replace(/\b\d{6}\s*[-–]\s*[1-8]\d{6}\b/g,'[주민번호]').replace(/0?1[016789][- .]?\d{3,4}[- .]?\d{4}/g,'[전화번호]').replace(/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g,'[이메일]');for(const term of $('terms').value.split(/[,\n]/).map(s=>s.trim()).filter(Boolean).sort((a,b)=>b.length-a.length))out=out.split(term).join('[추가 마스킹]');return out}
$('mask').onclick=()=>{$('transcript').value=maskLocal($('transcript').value);invalidate();speakerControls();say('화면 마스킹을 적용했습니다. 남은 개인정보를 확인해 주세요.')};
function selectedText(){const controls=[...$('speakers').querySelectorAll('input')];if(!controls.length)return $('transcript').value;const chosen=new Set(controls.filter(x=>x.checked).map(x=>x.value));let include=false;return $('transcript').value.split('\n').filter(line=>{const match=line.match(/^([^:：]{1,30})[:：]/);if(match)include=chosen.has(match[1].trim());return include}).join('\n')}
function buildLine(){$('output').value=Object.entries(labels).map(([k,label])=>`${label}: ${record[k].replace(/[\r\n/]+/g,' ')}`).join(' / ')}
$('summarize').onclick=async()=>{
 const text=selectedText();if(!text.trim())return say('대상 화자를 한 명 이상 선택해 주세요.',true);
 const version=epoch;controller=new AbortController();busy=true;updateButtons();say('선택한 대화로 상담이력 초안을 작성 중입니다.');
 try{
  const data=await readResponse(await fetch('/api/summary',{method:'POST',signal:controller.signal,headers:{'Content-Type':'application/json'},body:JSON.stringify({transcript:text,consultation_at:$('date').value,terms:$('terms').value,demo:transcriptDemo,reviewed:$('review').checked})}));if(version!==epoch)return;
  record=data.record;evidenceRecord=data.evidence||{};$('evidence').replaceChildren();for(const[k,title]of Object.entries(labels)){if(k==='consultation_at')continue;const p=document.createElement('p');p.textContent=title+' — '+((evidenceRecord[k]||[]).join(' / ')||'전사 근거 없음 · 확인 필요');$('evidence').append(p)}$('fields').replaceChildren();for(const[k,title]of Object.entries(labels)){const label=document.createElement('label');label.className='field';label.textContent=title;const t=document.createElement('textarea');t.id=`field-${k}`;t.rows=2;t.value=record[k];t.oninput=()=>{record[k]=t.value;buildLine()};label.append(t);$('fields').append(label)}
  buildLine();$('copy').disabled=$('download').disabled=false;document.querySelectorAll('.steps span')[2].classList.add('active');say(data.demo?'데모 초안입니다. 실제 음원 분석 결과가 아닙니다.':'초안과 발화 근거를 확인해 주세요. '+(data.warnings||[]).join(' / '));$('output').scrollIntoView({behavior:'smooth',block:'center'});
 }catch(e){if(version===epoch&&e.name!=='AbortError')say(e.message,true)}
 finally{if(version===epoch){busy=false;controller=null;updateButtons()}}
};
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText($('output').value);say('상담이력 초안을 복사했습니다.')}catch{$('output').select();say('Ctrl+C로 선택된 내용을 복사해 주세요.')}};
$('download').onclick=()=>{const url=URL.createObjectURL(new Blob([JSON.stringify({...record,edited_line:$('output').value,evidence:evidenceRecord,note:'근거는 자동 생성 당시 전사를 기준으로 하며 수동 수정 후에는 재확인이 필요합니다.'},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='consultation-draft.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
window.addEventListener('beforeunload',()=>{controller?.abort();stream?.getTracks().forEach(t=>t.stop());if(previewUrl)URL.revokeObjectURL(previewUrl)});

updateButtons();

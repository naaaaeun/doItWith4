const $ = id => document.getElementById(id);
const BUILD = '1.5.2 · clova-workflow-2';
const API_BUILD = 'clova-workflow-2';
let tagGroups = [];
let previousTagLine = '';
let asrName = "CLOVA Speech", asrCalls = 1;
let termRules = [{
  from: '농화민',
  to: '농어민'
}, {
  from: '경영차',
  to: '경영체'
}];

let blob = null,
  recorder = null,
  stream = null,
  chunks = [],
  tick = null,
  started = 0,
  busy = false,
  preparing = false,
  epoch = 0,
  controller = null,
  previewUrl = null;
let segments = [],
  record = null,
  authRequired = false,
  authenticated = false,
  apiConfigured = false,
  serverCompatible = false,
  audioContext = null,
  meterTimer = null,
  statusTimer = null;

function say(text, error = false, ttl = 3000) {
  if (error) ttl = 0;
  clearTimeout(statusTimer);
  $('status').hidden = false;
  $('status').textContent = text;
  $('status').classList.toggle('error', error);
  if (ttl) statusTimer = setTimeout(() => {
    $('status').hidden = true;
  }, ttl);
}
async function readResponse(response) {
  let data;
  try {
    data = await response.json()
  } catch {
    throw Error('응답을 읽지 못했습니다.' + ` (HTTP ${response.status})`)
  }
  if (response.status === 401) {
    authenticated = false;
    clearSession(true);
    updateButtons();
  }
  if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : `요청 실패 (HTTP ${response.status})`);
  return data;
}
async function refreshStatus() {
  try {
    const s = await readResponse(await fetch('/api/status'));
    authRequired = s.auth_required;
    authenticated = s.authenticated;
    apiConfigured = s.configured;
    asrName = s.asr_provider === "openai" ? "OpenAI" : "CLOVA Speech";
    asrCalls = s.asr_calls || 1;
    $('engineInfo').textContent = `음성인식 ${asrName} · 분석 API ${asrCalls}회 · 초안 GPT 1회`;
    termRules = s.term_rules || termRules;
    serverCompatible = s.version === '1.5.2' && s.build === API_BUILD && s.assets_ready === true;
    const alert = $('versionAlert');
    alert.hidden = serverCompatible;
    alert.textContent = serverCompatible ? '' : `배포 확인 필요 · 화면 ${BUILD} / 서버 ${s.version} (${s.build||'이전 빌드'}). app.py와 static 폴더 전체를 같은 앱 경로에 올린 뒤 다시 배포하세요.`;
    $('apiState').textContent = `화면 ${BUILD} / 서버 ${s.version} · ${s.configured?'API 설정됨':'API 설정 필요'}`;
    $('authState').textContent = authRequired ? (authenticated ? (s.access_role === 'developer' ? '개발자 로그인 · API 사용료 발생' : '체험 로그인 완료') : '체험 코드로 로그인하세요.') : '개인 PC 실행';
    $('loginForm').hidden = !authRequired;
    $('logout').hidden = !authenticated || !authRequired;
    if (!serverCompatible) say('화면과 서버 버전이 다릅니다. Render 배포 브랜치와 커밋을 확인하세요.', true);
    updateButtons();
  } catch (e) {
    say(e.message, true);
  }
}
$('loginForm').onsubmit = async e => {
  e.preventDefault();
  $('login').disabled = true;
  try {
    await readResponse(await fetch('/api/login', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        code: $('accessCode').value
      })
    }));
    $('accessCode').value = '';
    await refreshStatus();
    say('로그인했습니다. 녹음을 시작할 수 있습니다.', false, 3000);
  } catch (e) {
    say(e.message, true);
  } finally {
    $('login').disabled = false;
  }
};
$('logout').onclick = async () => {
  clearSession(true);
  try {
    await readResponse(await fetch('/api/logout', {
      method: 'POST'
    }));
    await refreshStatus();
    say('로그아웃했습니다.', false, 3000);
  } catch (e) {
    say(e.message, true);
  }
};

function clearResult() {
  record = null;
  tagGroups = [];
  previousTagLine = '';
  renderTags();
  $('recordNote').textContent = '생성 후 내용을 확인하고 수정하세요.';
  $('evidence').replaceChildren();
  $('output').value = '';
  $('copy').disabled = true;
}

function invalidate() {
  epoch++;
  clearResult();
  $('review').checked = false;
  updateButtons();
}

$('complaint').onchange = () => {
  if (recorder?.state !== 'recording') invalidate();
};

function updateButtons() {
  const recording = recorder?.state === 'recording',
    locked = busy || preparing,
    blocked = (authRequired && !authenticated) || !apiConfigured || !serverCompatible;
  $('start').disabled = blocked || locked || recording || !$('consent').checked;
  $('consent').disabled = locked || recording;
  $('stop').disabled = !recording;
  $('transcribe').disabled = blocked || locked || recording || !blob;
  $('summarize').disabled = blocked || locked || recording || !$('review').checked || !$('transcript').value.trim();
  $('clearAudio').disabled = !(blob || recording || locked || segments.length || record);
  $('complaint').disabled = locked;
  for (const id of ['micDevice', 'refreshMics', 'flaggedOnly', 'keepAudio', 'terms', 'visitMode', 'selectedOnly', 'review', 'mask', 'selectAll', 'selectNone', 'pasteTranscript', 'loadTranscript']) $(id).disabled = locked || recording;
  $('speakers').querySelectorAll('input').forEach(x => x.disabled = locked || recording);
  $('segmentList').querySelectorAll('input').forEach(x => x.disabled = locked || recording);
  $('segmentList').querySelectorAll('textarea').forEach(x => x.disabled = locked || recording);
  $('segmentList').querySelectorAll('button').forEach(x => x.disabled = locked || recording || !blob);
}

function previewAudio() {
  playbackEnd = null;
  $('audioPreview').pause();
  $('audioPreview').removeAttribute('src');
  $('audioPreview').load();
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  $('audioPreview').hidden = !blob;
  if (blob) {
    previewUrl = URL.createObjectURL(blob);
    $('audioPreview').src = previewUrl;
  }
}

function releaseAudio() {
  stopMeter();
  if (recorder) {
    recorder.ondataavailable = null;
    recorder.onstop = null;
    recorder.onerror = null;
    if (recorder.state === 'recording') recorder.stop();
    recorder = null;
  }
  stream?.getTracks().forEach(t => t.stop());
  stream = null;
  clearInterval(tick);
  tick = null;
  blob = null;
  chunks = [];
  previewAudio();
  $('timer').textContent = '00:00';
  $('pulse').classList.remove('recording');
  $('recordState').textContent = '녹음 준비';
  $('fileInfo').textContent = '녹음 없음';
}

function clearDiagnostics() {
  $('rawResponse').value = '';
  $('rawBox').hidden = true;
  $('qualityReport').textContent = '';
  $('reviewItems').textContent = '';
}

function clearSession(all = false) {
  const pending = busy;
  controller?.abort();
  controller = null;
  busy = false;
  preparing = false;
  releaseAudio();
  segments = [];
  $('pasteTranscript').value = '';
  clearDiagnostics();
  $('transcribe').hidden = true;
  $('selectedOnly').checked = true;
  $('flaggedOnly').checked = false;
  $('visitMode').value = 'auto';
  $('complaint').checked = false;
  invalidate();
  renderSegments();
  if (all) {
    $('terms').value = '';
    $('consent').checked = false;
  }
  say('녹음·전사·초안을 지웠습니다.' + (pending ? ' 이미 전송한 API 요청은 완료·과금될 수 있습니다.' : ''));
}

function selectedText() {
  return segments.filter(s => s.included && s.text.trim()).map(s => `${s.speaker}: ${s.text.trim()}`).join('\n');
}

function syncTranscript() {
  $('transcript').value = selectedText();
  const chosen = segments.filter(x => x.included && x.text.trim());
  $('selectionCount').textContent = `선택한 화자 ${new Set(chosen.map(x=>x.speaker)).size}명 · ${chosen.length}개 발언 포함`;
  $('reviewItems').textContent = chosen.length ? `확인 표시 ${chosen.filter(s=>(s.review_reasons||[]).length).length}구간 · 필요한 경우 아래 검토를 펼치세요.` : '모든 화자가 선택되었습니다. 옆자리 화자나 발언을 체크 해제하세요.';
  updateButtons();
}

function speakerControls() {
  const box = $('speakers');
  box.replaceChildren();
  for (const name of new Set(segments.filter(s => s.text.trim()).map(s => s.speaker))) {
    const group = segments.filter(s => s.speaker === name && s.text.trim()),
      card = document.createElement('div');
    card.className = 'speaker-card';
    const label = document.createElement('label'),
      input = document.createElement('input');
    input.type = 'checkbox';
    input.value = name;
    input.checked = group.every(s => s.included);
    input.indeterminate = !input.checked && group.some(s => s.included);
    input.onchange = () => {
      segments.filter(s => s.speaker === name).forEach(s => s.included = input.checked);
      invalidate();
      renderSegments();
    };
    label.append(input, document.createTextNode(' ' + name));
    card.append(label);
    const sample = document.createElement('p');
    sample.className = 'speaker-sample';
    sample.textContent = group.slice(0, 3).map(s => s.text).join(' ').slice(0, 160);
    card.append(sample);
    const available = group.find(s => s.start !== null && s.end - s.start >= 1) || group.find(s => s.start !== null);
    if (available) {
      const play = document.createElement('button');
      play.type = 'button';
      play.textContent = '목소리 듣기';
      play.disabled = !blob;
      play.onclick = () => playSegment({
        ...available,
        end: Math.min(available.end, available.start + 6)
      });
      card.append(play);
    }
    box.append(card);
  }
  if (!segments.length) box.textContent = '전사가 끝나면 목소리별 선택 카드가 표시됩니다.';
}

function clock(seconds) {
  return `${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(Math.floor(seconds%60)).padStart(2,'0')}`;
}

function renderSegments() {
  speakerControls();
  $('segmentList').replaceChildren();
  let shown = 0;
  for (const s of segments) {
    if (!s.text.trim() || ($('selectedOnly').checked && !s.included) || ($('flaggedOnly').checked && !(s.review_reasons || []).length)) continue;
    shown++;
    const row = document.createElement('div');
    row.className = 'utterance-row' + (s.included ? '' : ' excluded') + ((s.review_reasons || []).length ? ' flagged' : '');
    const check = document.createElement('input');
    check.type = 'checkbox';
    check.checked = s.included;
    check.setAttribute('aria-label', s.speaker + ' 발언 포함');
    check.onchange = () => {
      s.included = check.checked;
      invalidate();
      renderSegments();
    };
    const time = document.createElement('button');
    time.className = 'time';
    time.type = 'button';
    time.textContent = s.start === null ? '—' : clock(s.start);
    time.disabled = !blob || s.start === null;
    time.onclick = () => playSegment(s);
    const name = document.createElement('input');
    name.className = 'speaker-name';
    name.type = 'text';
    name.value = s.speaker;
    name.maxLength = 30;
    name.setAttribute('aria-label', '발언 화자 수정');
    name.onchange = () => {
      s.speaker = name.value.replace(/[:：\r\n]/g, ' ').trim() || '화자 불명';
      invalidate();
      renderSegments();
    };
    const text = document.createElement('textarea');
    text.rows = Math.min(3, Math.max(1, Math.ceil(s.text.length / 65)));
    text.value = s.text;
    text.setAttribute('aria-label', '발언 내용 수정');
    text.oninput = () => {
      s.text = text.value;
      invalidate();
      syncTranscript();
    };
    const info = document.createElement('details');
    info.className = 'row-info';
    const toggle = document.createElement('summary');
    toggle.textContent = '⋯';
    toggle.title = '원문·확인 표시';
    info.append(toggle);
    const note = document.createElement('p');
    note.className = 'note';
    note.textContent = (s.review_reasons || []).join(' / ') || '별도 확인 표시 없음';
    info.append(note);
    if (s.original_text && s.original_text !== s.text) {
      const original = document.createElement('p');
      original.className = 'note';
      original.textContent = '보정 전: ' + s.original_text;
      info.append(original);
    }
    row.append(check, time, name, text, info);
    $('segmentList').append(row);
  }
  if (!shown) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = segments.length ? '화자를 선택하거나 보기 조건을 바꾸세요.' : '녹음 분석 후 발언별로 선택·수정할 수 있습니다.';
    $('segmentList').append(empty);
  }
  const changes = segments.filter(s => s.included).flatMap(s => s.term_changes || []);
  $('correctionDetails').hidden = !changes.length;
  $('correctionTitle').textContent = `용어 표기 보정 ${changes.length}건`;
  $('correctionList').replaceChildren();
  for (const change of changes) {
    const p = document.createElement('p');
    p.textContent = change.from + ' → ' + change.to;
    $('correctionList').append(p);
  }
  syncTranscript();
}

function textSegments(text) {
  const output = [];
  let speaker = '화자 불명';
  for (const line of String(text || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean)) {
    const heading = line.match(/^((?:(?:화자|참석자|[Ss]peaker)\s*[^:：]{1,20}|상담원|상담자|고객|직원))[:：]?$/);
    if (heading) {
      speaker = heading[1].replace(/[:：]$/, '').trim();
      continue;
    }
    const turn = line.match(/^((?:(?:화자|참석자|[Ss]peaker)\s*[^:：]{1,20}|상담원|상담자|고객|직원))[:：]\s*(.*)$/);
    if (turn) speaker = turn[1].trim();
    const content = turn ? turn[2] : line;
    if (content.trim()) output.push({
      id: output.length,
      speaker,
      start: null,
      end: null,
      text: content.trim(),
      included: true
    });
  }
  return output;
}

function applyTerms(rows) {
  const context = rows.map(s => s.text).join(' ');
  const farm = /농사|경작|농어민|농업|농민|경영체/.test(context);
  for (const s of rows) {
    s.term_changes = s.term_changes || [];
    s.original_text = s.original_text || s.text;
    for (const rule of termRules) {
      if (farm && s.text.includes(rule.from)) {
        s.text = s.text.split(rule.from).join(rule.to);
        s.term_changes.push(rule);
      }
    }
    s.review_reasons = s.review_reasons || [];
    for (const phrase of ['보물지원', '나쁘게당', '[확인 불가]', '[겹침]'])
      if (s.text.includes(phrase) && !s.review_reasons.includes('표현 확인: ' + phrase)) s.review_reasons.push('표현 확인: ' + phrase);
  }
  return rows;
}

function editableSegments(data) {
  if (Array.isArray(data.segments) && data.segments.length) return applyTerms(data.segments.map(s => ({
    ...s,
    included: true
  })));
  return applyTerms(textSegments(data.transcript));
}
$('loadTranscript').onclick = () => {
  const text = $('pasteTranscript').value;
  if (!text.trim()) return say('이미 받은 전사를 붙여넣으세요.', true);
  if (text.length > 45000) return say('전사는 45,000자 이내로 입력하세요.', true);
  clearSession(false);
  segments = applyTerms(textSegments(maskLocal(text)));
  renderSegments();
  $('qualityReport').textContent = '붙여넣은 전사 · 음성 재전송 없음 · 원음 대조 후 사용하세요.';
  say('발언 카드를 불러왔습니다. 제외할 발언을 체크 해제하고 내용을 검토하세요.');
};
let playbackEnd = null;

function playSegment(s) {
  if (!blob || s.start === null) return say('구간 재생은 녹음을 메모리에 유지한 경우 사용할 수 있습니다.', true);
  const audio = $('audioPreview');
  audio.pause();
  audio.currentTime = s.start;
  playbackEnd = s.end;
  audio.play().catch(() => say('재생 버튼을 눌러 원음을 확인하세요.', true));
}
$('audioPreview').ontimeupdate = () => {
  if (playbackEnd !== null && $('audioPreview').currentTime >= playbackEnd) {
    $('audioPreview').pause();
    playbackEnd = null;
  }
};
$('flaggedOnly').onchange = renderSegments;
$('selectedOnly').onchange = renderSegments;
$('visitMode').onchange = invalidate;
$('selectAll').onclick = () => {
  segments.forEach(s => s.included = true);
  invalidate();
  renderSegments();
};
$('selectNone').onclick = () => {
  segments.forEach(s => s.included = false);
  invalidate();
  renderSegments();
};
$('review').onchange = updateButtons;
$('consent').onchange = updateButtons;
$('terms').oninput = invalidate;
$('clearAudio').onclick = () => clearSession(false);
$('reset').onclick = () => clearSession(true);
$('start').onclick = async () => {
  if (!$('consent').checked) return say('외부 전송에 동의한 뒤 녹음을 시작하세요.', true);
  if (busy || preparing || recorder) return;
  let version = epoch;
  try {
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) throw Error('Chrome/Edge에서 HTTPS 주소 또는 localhost로 접속하고 마이크 권한을 허용하세요.');
    preparing = true;
    updateButtons();
    const audio = {
      channelCount: {
        ideal: 1
      },
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: false
    };
    if ($('micDevice').value) audio.deviceId = {
      exact: $('micDevice').value
    };
    const next = await navigator.mediaDevices.getUserMedia({
      audio
    });
    if (version !== epoch) {
      next.getTracks().forEach(t => t.stop());
      return;
    }
    const priorConsultation = segments.length || blob || record;
    releaseAudio();
    if (priorConsultation) {
      $('visitMode').value = 'auto';
      $('complaint').checked = false;
    }
      $('pasteTranscript').value = '';
    stream = next;
    segments = [];
    clearDiagnostics();
    invalidate();
    version = epoch;
    renderSegments();
    startMeter(stream);
    refreshMicrophones();
    const mime = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'].find(x => MediaRecorder.isTypeSupported(x));
    recorder = new MediaRecorder(stream, mime ? {
      mimeType: mime,
      audioBitsPerSecond: 64000
    } : {
      audioBitsPerSecond: 64000
    });
    let bytes = 0;
    recorder.ondataavailable = e => {
      if (e.data.size) {
        chunks.push(e.data);
        bytes += e.data.size;
        if (bytes > 20 * 1024 * 1024 && recorder?.state === 'recording') recorder.stop();
      }
    };
    recorder.onstop = () => {
      const type = recorder.mimeType;
      recorder.ondataavailable = null;
      recorder.onstop = null;
      recorder.onerror = null;
      recorder = null;
      blob = new Blob(chunks, {
        type
      });
      chunks = [];
      stopMeter();
      stream?.getTracks().forEach(t => t.stop());
      stream = null;
      clearInterval(tick);
      $('pulse').classList.remove('recording');
      $('recordState').textContent = '녹음 완료';
      $('fileInfo').textContent = `브라우저 녹음 · ${(blob.size/1024/1024).toFixed(1)} MB`;
      previewAudio();
      updateButtons();
      if (blob.size > 20 * 1024 * 1024) return say('녹음이 20MB를 초과했습니다. 더 짧게 녹음하세요.', true);
      if ($('consent').checked) analyzeRecording();
    };
    recorder.onerror = () => {
      releaseAudio();
      updateButtons();
      say('마이크 녹음을 완료하지 못했습니다.', true);
    };
    preparing = false;
    recorder.start(1000);
    started = Date.now();
    tick = setInterval(() => {
      const seconds = Math.floor((Date.now() - started) / 1000);
      $('timer').textContent = clock(seconds);
      if (seconds >= 900 && recorder?.state === 'recording') recorder.stop();
    }, 500);
    $('pulse').classList.add('recording');
    $('recordState').textContent = '녹음 중 · 최대 15분';
    updateButtons();
    say('상담 완료를 누르면 전사를 시작합니다.');
  } catch (e) {
    if (version !== epoch) return;
    preparing = false;
    releaseAudio();
    updateButtons();
    say(e.name === 'NotAllowedError' ? '마이크 권한을 허용하세요.' : e.message, true);
  }
};
$('stop').onclick = () => {
  if (recorder?.state === 'recording') recorder.stop();
};
async function analyzeRecording() {
  if (busy || preparing || recorder) return;
  $('transcribe').hidden = true;
  if (!serverCompatible) return say('화면과 서버 버전을 먼저 확인하세요.', true);
  if (authRequired && !authenticated) return say('체험 코드로 로그인하세요.', true);
  if (!blob) return say('먼저 마이크로 녹음하세요.', true);
  if (!$('consent').checked) return say('외부 API 전송에 동의해 주세요.', true);
  if (blob.size > 20 * 1024 * 1024) return say('20MB 이내로 녹음하세요.', true);
  clearDiagnostics();
  segments = [];
  invalidate();
  renderSegments();
  const version = epoch;
  controller = new AbortController();
  busy = true;
  updateButtons();
  const ext = blob.type.includes('mp4') ? '.mp4' : blob.type.includes('ogg') ? '.ogg' : '.webm';
  say(`${asrName} 음성인식·화자 분석 중입니다. API ${asrCalls}회 요청합니다.`, false, 0);
  try {
    const data = await readResponse(await fetch('/api/transcribe', {
      method: 'POST',
      signal: controller.signal,
      headers: {
        'Content-Type': 'application/octet-stream',
        'X-App-Build': API_BUILD,
        'X-Consent': 'true',
        'X-Mask-Terms': encodeURIComponent($('terms').value),
        'X-Audio-Extension': ext
      },
      body: blob
    }));
    if (version !== epoch) return;
    if (data.needs_format_review) {
      $('rawResponse').value = data.raw_response || '';
      $('rawBox').hidden = false;
      $('rawBox').open = true;
    } else {
      segments = editableSegments(data);
    }
    if (!$('keepAudio').checked) releaseAudio();
    renderSegments();
    if (data.audio_quality) {
      const q = data.audio_quality;
      $('qualityReport').textContent = `${asrName} · 녹음 ${Math.round(q.duration_seconds)}초 · 용어 표기 보정 ${data.term_change_count||0}건 · 확인 표시 ${data.review_count||0}구간\n` + (q.warnings || []).join(' / ');
    }
    say(data.warning);
    document.querySelectorAll('.steps span')[1].classList.add('active');
  } catch (e) {
    if (version === epoch && e.name !== 'AbortError') {
      $('transcribe').hidden = !blob;
      say(e.message, true);
    }
  } finally {
    if (version === epoch) {
      busy = false;
      controller = null;
      updateButtons();
    }
  }
}
$('transcribe').onclick = analyzeRecording;

function maskLocal(text) {
  let out = text.replace(/\b\d{6}\s*[-–]?\s*[1-8]\d{6}\b/g, '[주민번호]').replace(/0?1[016789][- .]?\d{3,4}[- .]?\d{4}/g, '[전화번호]').replace(/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g, '[이메일]');
  for (const term of $('terms').value.split(/[,\n]/).map(s => s.trim()).filter(Boolean).sort((a, b) => b.length - a.length)) out = out.split(term).join('[추가 마스킹]');
  return out;
}
$('mask').onclick = () => {
  segments.forEach(s => {
    s.text = maskLocal(s.text);
    if (s.original_text) s.original_text = maskLocal(s.original_text);
  });
  $('pasteTranscript').value = maskLocal($('pasteTranscript').value);
  $('rawResponse').value = maskLocal($('rawResponse').value);
  invalidate();
  renderSegments();
  say('마스킹을 적용했습니다. 남은 개인정보를 확인하세요.');
};
$('summarize').onclick = async () => {
  const transcript = selectedText();
  if (!serverCompatible) return say('화면과 서버 버전을 먼저 확인하세요.', true);
  if (!transcript.trim() || !$('review').checked) return say('대상 발언과 개인정보를 확인하세요.', true);
  const version = epoch;
  controller = new AbortController();
  busy = true;
  updateButtons();
  say('선택한 대화로 상담이력 생성 중입니다.', false, 0);
  try {
    const data = await readResponse(await fetch('/api/summary', {
      method: 'POST',
      signal: controller.signal,
      headers: {
        'Content-Type': 'application/json',
        'X-App-Build': API_BUILD
      },
      body: JSON.stringify({
        transcript,
        is_complaint: $('complaint').checked,
        visit_mode: $('visitMode').value || 'auto',
        terms: $('terms').value,
        reviewed: true
      })
    }));
    if (version !== epoch) return;
      record = data.record;
    tagGroups = (data.classifications || []).map(row => ({
      ...row,
      included: true
    }));
    renderTags();
    $('output').value = data.line;
    previousTagLine = selectedTags().join(' ');
    syncTagsToOutput();
    $('evidence').replaceChildren();
    const quotes = [...new Set(Object.values(data.evidence || {}).flat())];
    for (const quote of quotes) {
      const p = document.createElement('p');
      p.textContent = quote;
      $('evidence').append(p);
    }
    $('recordNote').textContent = data.visit_basis === 'default' ? '대리·동반 방문 언급이 없어 본인내방을 기본 표기했습니다.' : data.visit_basis === 'manual' ? '직원 지정 방문구분을 적용했습니다.' : '대화에 언급된 방문구분을 적용했습니다.';
    $('copy').disabled = false;
    say('상담이력을 확인한 뒤 복사하세요. ' + (data.warnings || []).join(' / '));
  } catch (e) {
    if (version === epoch && e.name !== 'AbortError') say(e.message, true);
  } finally {
    if (version === epoch) {
      busy = false;
      controller = null;
      updateButtons();
    }
  }
};
$('copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText($('output').value);
    say('상담 일지를 복사했습니다.', false, 3000);
  } catch {
    $('output').select();
    say('Ctrl+C로 복사하세요.');
  }
};

function selectedTags() {
  const tags = [];
  for (const row of tagGroups.filter(row => row.included)) {
    for (const tag of [row.group_tag, row.tag])
      if (!tags.includes(tag)) tags.push(tag);
  }
  return tags;
}

function syncTagsToOutput() {
  const output = $('output');
  const lines = output.value.split('\n');
  if (previousTagLine && lines[lines.length - 1].trim() === previousTagLine) lines.pop();
  previousTagLine = selectedTags().join(' ');
  const history = lines.join('\n').trimEnd();
  output.value = history + (previousTagLine ? '\n' + previousTagLine : '');
}

function renderTags() {
  const box = $('hashtagList');
  box.replaceChildren();
  for (const row of tagGroups) {
    const card = document.createElement('details');
    card.className = 'tag-card';
    const heading = document.createElement('summary'),
      check = document.createElement('input');
    check.type = 'checkbox';
    check.checked = row.included;
    check.setAttribute('aria-label', row.label + ' 해시태그 포함');
    check.onclick = e => e.stopPropagation();
    check.onchange = () => {
      row.included = check.checked;
      $('copyTags').disabled = !selectedTags().length;
      syncTagsToOutput();
    };
    const label = document.createElement('span');
    label.textContent = row.group_tag + ' ' + row.tag;
    heading.append(check, label);
    card.append(heading);
    for (const source of row.evidence || []) {
      const line = document.createElement('p');
      line.textContent = source;
      card.append(line);
    }
    box.append(card);
  }
  $('hashtagStatus').textContent = record ? (tagGroups.length ? '선택한 상담 대화를 바탕으로 분류했습니다.' : '등록된 세부 분류를 뒷받침하는 발언을 찾지 못했습니다.') : '상담이력을 생성하면 선택한 대화에 맞는 해시태그를 함께 표시합니다.';
  $('copyTags').disabled = !selectedTags().length;
}
$('copyTags').onclick = async () => {
  const text = selectedTags().join(' ');
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    say('해시태그를 복사했습니다.');
  } catch {
    say('해시태그를 선택해 Ctrl+C로 복사하세요.', true);
  }
};
$('copyRaw').onclick = async () => {
  try {
    await navigator.clipboard.writeText($('rawResponse').value);
    say('공유 전 남은 개인정보를 확인하세요.');
  } catch {
    $('rawResponse').select();
  }
};
async function refreshMicrophones() {
  if (!navigator.mediaDevices?.enumerateDevices) return;
  try {
    const selected = $('micDevice').value,
      devices = await navigator.mediaDevices.enumerateDevices();
    $('micDevice').replaceChildren();
    const first = document.createElement('option');
    first.value = '';
    first.textContent = '기본 마이크';
    $('micDevice').append(first);
    let i = 0;
    for (const d of devices.filter(x => x.kind === 'audioinput')) {
      const o = document.createElement('option');
      o.value = d.deviceId;
      o.textContent = d.label || `마이크 ${++i}`;
      $('micDevice').append(o);
    }
    if (devices.some(x => x.deviceId === selected)) $('micDevice').value = selected;
  } catch {
    say('마이크 목록 권한을 확인하세요.', true);
  }
}

function stopMeter() {
  clearInterval(meterTimer);
  meterTimer = null;
  if (audioContext) {
    audioContext.close().catch(() => {});
    audioContext = null;
  }
  $('inputLevel').value = 0;
  $('levelText').textContent = '녹음 중 입력 음량을 확인할 수 있습니다.';
}

function startMeter(input) {
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return;
  try {
    audioContext = new AC();
    audioContext.resume().catch(() => {});
    const source = audioContext.createMediaStreamSource(input),
      analyser = audioContext.createAnalyser();
    analyser.fftSize = 2048;
    source.connect(analyser);
    const samples = new Float32Array(2048);
    let quiet = 0;
    meterTimer = setInterval(() => {
      analyser.getFloatTimeDomainData(samples);
      let energy = 0,
        peak = 0;
      for (const x of samples) {
        energy += x * x;
        peak = Math.max(peak, Math.abs(x));
      }
      const db = 20 * Math.log10(Math.max(Math.sqrt(energy / samples.length), 1e-8));
      $('inputLevel').value = Math.max(0, Math.min(100, (db + 60) / 60 * 100));
      quiet = db < -45 ? quiet + 1 : 0;
      $('levelText').textContent = peak > .98 ? '입력이 너무 큽니다. 마이크 음량을 낮추세요.' : quiet >= 12 ? '작은 소리 또는 침묵 · 말할 때도 작으면 마이크를 가까이 옮기세요.' : `입력 ${Math.round(db)} dBFS`;
    }, 250);
  } catch {
    stopMeter();
  }
}
$('refreshMics').onclick = refreshMicrophones;
window.addEventListener('beforeunload', () => {
  controller?.abort();
  releaseAudio();
});
renderTags();
renderSegments();
updateButtons();
refreshStatus();
refreshMicrophones();


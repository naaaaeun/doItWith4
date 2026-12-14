const $ = id => document.getElementById(id);
const BUILD = '1.7.0 · release';
const API_BUILD = 'release';
let devUploadEnabled = false;
let uploadedExtension = '';
let termRules = [{
  from: '농화민',
  to: '농어민'
}, {
  from: '경영차',
  to: '경영체'
}, {
  from: '경련체',
  to: '경영체'
}, {
  from: '경련차',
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
    devUploadEnabled = authenticated && s.dev_upload_enabled === true;
    $('devUpload').hidden = !devUploadEnabled;
    if (!devUploadEnabled) $('devUpload').open = false;
    termRules = s.term_rules || termRules;
    serverCompatible = s.version === '1.7.0' && s.build === API_BUILD && s.assets_ready === true;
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

function renderHighlights(element, text, pattern, tag, className = '') {
  const parts = [];
  let end = 0;
  for (const match of text.matchAll(pattern)) {
    parts.push(document.createTextNode(text.slice(end, match.index)));
    const mark = document.createElement(tag);
    mark.className = className;
    mark.textContent = match[0];
    parts.push(mark);
    end = match.index + match[0].length;
  }
  parts.push(document.createTextNode(text.slice(end)));
  element.replaceChildren(...parts);
}

const enrollment = /(?<!(?:중위수 기준으로 |미|안 ))(?<![가-힣])(?:(?:기타\s*)?임의\s*(?:계속\s*)?|국민연금\s*)?가입\s*(?:처리|완료)(?!\s*(?:예정|여부|필요|불가|안내|하기로|되지))/u;
const medianPrefix = '중위수 기준으로 ';
let medianPosition = null;

const keyFacts = /\[(?:금액|개월 수|날짜) 확인 필요\]|확인\s*필요|(?:약\s*)?\d[\d,]*\s*(?:만\s*(?:[\d,]+\s*)?)?원|\d+\s*개월|(?:다음|이번)\s*달\s*말일|\d{2,4}년\s*\d+월\s*(?:\d+일|말일)|\d+월\s*(?:\d+일|말일)/g;

function refreshOutput() {
  renderHighlights($('outputPreview'), $('output').value, keyFacts, 'strong');
  renderHistoryItems();
}

$('output').oninput = () => {
  refreshOutput();
  $('copy').disabled = !$('output').value.trim();
};
$('output').onscroll = () => {
  $('outputPreview').scrollTop = $('output').scrollTop;
};
function applyMedian() {
  const output = $('output');
  if (!output.value.trim()) return;
  if ($('medianConfirmed').checked && medianPosition === null) {
    const bodyEnd = output.value.indexOf('\n\n');
    const boundary = bodyEnd < 0 ? output.value.length : bodyEnd;
    const match = enrollment.exec(output.value.slice(0, boundary));
    if (match) {
      medianPosition = {index: match.index, text: medianPrefix};
    } else if (!output.value.includes(medianPrefix + '가입 처리')) {
      medianPosition = {index: boundary, text: ' / ' + medianPrefix + '가입 처리'};
    }
    if (medianPosition) {
      const {index, text} = medianPosition;
      output.value = output.value.slice(0, index) + text + output.value.slice(index);
    }
  } else if (!$('medianConfirmed').checked && medianPosition) {
    const {index, text} = medianPosition;
    const at = output.value.startsWith(text, index) ? index : output.value.indexOf(text);
    if (at >= 0) output.value = output.value.slice(0, at) + output.value.slice(at + text.length);
    medianPosition = null;
  }
  refreshOutput();
}
$('medianConfirmed').onchange = applyMedian;

const savedAudio = [];
let selectedAudio = null;
let historyEvidence = [];
let draftMeta = null;
let audioSequence = 0;
const savedFields = ['complaint', 'medianConfirmed'];

let activeHistoryItem = null;
let editing = false;

function splitHistory(value) {
  const at = value.indexOf('\n\n');
  const body = at < 0 ? value : value.slice(0, at);
  return {
    items: body.split(/\s+\/\s+/).map(text => text.trim()).filter(Boolean),
    tags: at < 0 ? '' : value.slice(at + 2).trim()
  };
}

function evidenceFor(text) {
  return historyEvidence.find(item => item.label.trim() === text) ||
    historyEvidence.find(item => item.label.trim() && text.endsWith(item.label.trim()));
}

function renderHistoryItems() {
  const box = $('historyItems');
  const {items, tags} = splitHistory($('output').value);
  if (activeHistoryItem !== null && !items.includes(activeHistoryItem)) hideEvidence();
  if (!items.length) {
    const hint = document.createElement('span');
    hint.className = 'muted';
    hint.textContent = '상담이력을 생성하면 항목을 눌러 근거 발언을 확인할 수 있습니다.';
    box.replaceChildren(hint);
  } else {
    const parts = [];
    items.forEach((text, index) => {
      if (index) {
        const sep = document.createElement('span');
        sep.className = 'history-sep';
        sep.textContent = ' / ';
        parts.push(sep);
      }
      const item = evidenceFor(text);
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'history-item' + (item?.review ? ' review' : '') + (item ? '' : ' edited') +
        (text === activeHistoryItem ? ' active' : '');
      button.dataset.text = text;
      renderHighlights(button, text, keyFacts, 'strong');
      button.onclick = () => (activeHistoryItem === text ? hideEvidence() : showEvidence(text));
      parts.push(button);
    });
    box.replaceChildren(...parts);
  }
  $('historyTags').textContent = tags;
}

function hideEvidence() {
  activeHistoryItem = null;
  $('historyEvidence').replaceChildren();
  $('historyEvidence').hidden = true;
}

function showEvidence(text) {
  activeHistoryItem = text;
  const item = evidenceFor(text);
  const panel = $('historyEvidence');
  const title = document.createElement('p');
  title.className = 'evidence-title' + (item?.review ? ' review-required' : '');
  title.textContent = text;
  const parts = [title];
  const line = (content, className = '') => {
    const p = document.createElement('p');
    p.className = className;
    p.textContent = content;
    parts.push(p);
  };
  if (!item) {
    line('연결된 근거 발언이 없습니다. 직접 수정한 문구는 근거와 연결되지 않습니다.', 'note');
  } else {
    if (item.original) line('보류된 초안 · ' + item.original);
    if (item.reason) line('확인 이유 · ' + item.reason);
    if (item.scope && item.evidence.length) line(item.scope, 'note');
    for (const quote of item.evidence.length ? item.evidence : ['연결된 근거 발언 없음']) line(quote);
  }
  panel.replaceChildren(...parts);
  panel.hidden = false;
  renderHistoryItems();
}

function setEditing(flag) {
  editing = flag;
  $('historyEditor').hidden = !flag;
  $('historyView').hidden = flag;
  $('edit').textContent = flag ? '수정 완료' : '수정하기';
  if (flag) {
    hideEvidence();
    $('output').focus();
  } else {
    refreshOutput();
  }
}

$('edit').onclick = () => setEditing(!editing);
setEditing(false);

function showHistoryEvidence(items) {
  historyEvidence = items;
  hideEvidence();
  renderHistoryItems();
}

function saveConsultation() {
  if (!selectedAudio) return;
  selectedAudio.result = {
    segments, record, medianPosition,
    output: $('output').value,
    quality: $('qualityReport').textContent,
    raw: $('rawResponse').value,
    rawHidden: $('rawBox').hidden,
    historyEvidence,
    draftMeta,
    evidence: Array.from($('evidence').children, item => item.textContent),
    options: savedFields.map(id => $(id).checked)
  };
}

function renderAudioShelf() {
  const shelf = $('audioShelf');
  shelf.replaceChildren();
  if (!savedAudio.length) {
    shelf.textContent = '보관된 상담 없음';
    return;
  }
  shelf.textContent = '';
  for (const entry of savedAudio) {
    const row = document.createElement('div');
    row.className = 'saved-audio-row';
    const label = document.createElement('label');
    const radio = document.createElement('input');
    radio.type = 'radio';
    radio.name = 'saved-consultation';
    radio.checked = entry === selectedAudio;
    radio.onchange = () => {
      if (!radio.checked || entry === selectedAudio || busy || preparing || recorder) return;
      saveConsultation();
      showConsultation(entry, false);
    };
    const title = document.createElement('span');
    title.textContent = entry.label;
    title.title = entry.label;
    label.append(radio, title);
    row.append(label);
    shelf.append(row);
  }
}

function showConsultation(entry, redrawShelf = true) {
  selectedAudio = entry;
  invalidate();
  clearDiagnostics();
  blob = entry?.audio ?? null;
  uploadedExtension = entry?.extension ?? '';
  segments = entry?.result?.segments ?? [];
  const restored = entry?.result;
  for (const [index, id] of savedFields.entries()) $(id).checked = restored?.options[index] ?? false;
  if (restored) {
    record = restored.record;
    medianPosition = restored.medianPosition;
    $('output').value = restored.output;
    $('copy').disabled = !restored.output.trim();
    $('qualityReport').textContent = restored.quality;
    $('rawResponse').value = restored.raw;
    $('rawBox').hidden = restored.rawHidden;
    showHistoryEvidence(restored.historyEvidence || []);
    showDraftMeta(restored.draftMeta);
    for (const quote of restored.evidence) {
      const p = document.createElement('p');
      p.textContent = quote;
      $('evidence').append(p);
    }
  }
  $('timer').textContent = entry ? entry.duration : '00:00';
  $('recordState').textContent = entry ? '음원 선택 완료' : '녹음 준비';
  $('fileInfo').textContent = entry ? entry.label + ' · ' + (blob.size / 1024 / 1024).toFixed(1) + ' MB' : '녹음 없음';
  previewAudio();
  refreshOutput();
  if (redrawShelf) renderAudioShelf();
  renderSegments();
}

function addAudio(audio, extension = '', duration = '00:00') {
  const time = new Date().toLocaleTimeString('ko-KR');
  const entry = {
    audio, extension, duration,
    label: (extension ? '개발자 음원' : '상담 녹음') + ' ' + (++audioSequence) + ' · ' + time
  };
  savedAudio.unshift(entry);
  showConsultation(entry);
  $('audioShelf').scrollTop = 0;
}

function showDraftMeta(meta) {
  draftMeta = meta || null;
  $('draftMeta').textContent = meta
    ? `생성 ${meta.generated_at} · ${meta.model} · 프롬프트 ${meta.prompt_version} · v${meta.version}`
    : '';
}

function clearResult() {
  record = null;
  showDraftMeta(null);
  if (editing) setEditing(false);
  showHistoryEvidence([]);
  $('evidence').replaceChildren();
  $('output').value = '';
  medianPosition = null;
  refreshOutput();
  $('copy').disabled = true;
}

function invalidate() {
  epoch++;
  clearResult();
  updateButtons();
}

$('complaint').onchange = () => {
  if (recorder?.state !== 'recording') invalidate();
};

function updateButtons() {
  const recording = recorder?.state === 'recording',
    locked = busy || preparing,
    blocked = (authRequired && !authenticated) || !apiConfigured || !serverCompatible;
  $('start').disabled = blocked || locked || recording;
  $('stop').disabled = !recording;
  $('transcribe').disabled = blocked || locked || recording || !blob;
  $('devAudio').disabled = blocked || locked || recording || !devUploadEnabled;
  $('summarize').disabled = blocked || locked || recording || !$('transcript').value.trim();
  $('clearAudio').disabled = !(blob || recording || locked || segments.length || record);
  $('complaint').disabled = locked || recording;
  $('medianConfirmed').disabled = locked || recording;
  $('audioShelf').querySelectorAll('input').forEach(x => x.disabled = locked || recording);
  for (const id of ['micDevice', 'refreshMics', 'flaggedOnly', 'terms', 'selectedOnly', 'mask', 'selectAll', 'selectNone', 'pasteTranscript', 'loadTranscript']) $(id).disabled = locked || recording;
  $('speakers').querySelectorAll('input').forEach(x => x.disabled = locked || recording);
  $('segmentList').querySelectorAll('input').forEach(x => x.disabled = locked || recording);
  $('segmentList').querySelectorAll('textarea').forEach(x => x.disabled = locked || recording);
  $('segmentList').querySelectorAll('button').forEach(x => {
    x.disabled = locked || recording || (x.className === 'time' && (!blob || x.dataset.hasTime !== 'true'));
  });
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
  uploadedExtension = '';
  $('devAudio').value = '';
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
  if (all) savedAudio.length = 0;
  else saveConsultation();
  selectedAudio = null;
  releaseAudio();
  renderAudioShelf();
  segments = [];
  $('pasteTranscript').value = '';
  clearDiagnostics();
  $('selectedOnly').checked = true;
  $('flaggedOnly').checked = false;
  for (const id of savedFields) $(id).checked = false;
  invalidate();
  renderSegments();
  if (all) {


    $('terms').value = '';
    updateButtons();
  }
  say('녹음·전사·초안을 지웠습니다.' + (pending ? ' 이미 전송한 API 요청은 완료·과금될 수 있습니다.' : ''));
}

function selectedText() {
  return segments.filter(s => s.included && s.text.trim()).map(s => `${s.speaker_unassigned ? '화자 미분류' : s.speaker}: ${s.text.trim()}`).join('\n');
}

function syncTranscript() {
  $('transcript').value = selectedText();
  const chosen = segments.filter(x => x.included && x.text.trim());
  $('selectionCount').textContent = `선택한 화자 ${new Set(chosen.filter(s => !s.speaker_unassigned && s.speaker !== '화자 불명').map(s => s.speaker)).size}명 · ${chosen.length}개 발언 포함`;
  const backgroundCount = segments.filter(s => s.background_candidate && !s.included).length;
  const reviewCount = chosen.filter(s => (s.review_reasons || []).length).length;
  $('reviewItems').textContent = chosen.length ? (reviewCount ? `전사 확인이 필요한 발언 ${reviewCount}개` : '') : '상담에 포함할 발언을 선택하세요.';
  const reviewExcluded = segments.filter(s => s.primary_selected === false && !s.background_candidate && !s.included).length;
  const excluded = [
    backgroundCount ? '옆자리 대화 추정 ' + backgroundCount + '개' : '',
    reviewExcluded ? '역할 확인 ' + reviewExcluded + '개' : ''
  ].filter(Boolean);
  if (excluded.length) $('reviewItems').textContent += ' · ' + excluded.join(' · ') + ' 제외 · 선택 대화만을 해제하면 확인할 수 있습니다.';
  updateButtons();
}

function speakerControls() {
  const box = $('speakers');
  box.replaceChildren();
  for (const name of new Set(segments.filter(s => !s.speaker_unassigned && s.text.trim()).map(s => s.speaker))) {
    const group = segments.filter(s => !s.speaker_unassigned && s.speaker === name && s.text.trim()),
      card = document.createElement('div');
    card.className = 'speaker-card';
    const label = document.createElement('label'),
      input = document.createElement('input');
    input.type = 'checkbox';
    input.value = name;
    input.checked = group.every(s => s.included);
    input.indeterminate = !input.checked && group.some(s => s.included);
    input.onchange = () => {
      segments.filter(s => !s.speaker_unassigned && s.speaker === name).forEach(s => s.included = input.checked);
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
    time.dataset.hasTime = String(s.start !== null);
    time.textContent = s.start === null ? '—' : clock(s.start);
    time.disabled = !blob || s.start === null;
    time.onclick = () => playSegment(s);
    const name = document.createElement('input');
    name.className = 'speaker-name';
    name.type = 'text';
    name.value = s.speaker_unassigned ? '화자 미분류' : s.speaker;
    name.maxLength = 30;
    name.setAttribute('aria-label', '발언 화자 수정');
    name.onchange = () => {
      s.speaker_unassigned = false;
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
    let editor = text;
    const corrected = [...new Set((s.term_changes || []).map(change => change.to))]
      .filter(Boolean)
      .sort((a, b) => b.length - a.length)
      .map(word => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    if (corrected.length) {
      editor = document.createElement('details');
      const preview = document.createElement('summary');
      preview.title = '클릭하여 발언 수정';
      const pattern = new RegExp(corrected.join('|'), 'g');
      renderHighlights(preview, s.text, pattern, 'span', 'term-corrected');
      editor.append(preview, text);
      const onEdit = text.oninput;
      text.oninput = () => {
        onEdit();
        renderHighlights(preview, text.value, pattern, 'span', 'term-corrected');
      };
    }
    if (s.background_candidate) {
      const badge = document.createElement('small');
      badge.textContent = '옆자리 대화 추정';
      info.append(badge);
      toggle.textContent = '옆자리?';
      toggle.title = '옆자리 대화로 추정된 발언';
    }
    row.append(check, time, name, editor, info);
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
    const heading = line.match(/^((?:(?:화자|참석자|[Ss]peaker)\s*[^:：]{1,20}|상담원|상담자|상담사|상담직원|담당자|고객|직원|민원인|신청인|방문자))[:：]?$/);
    if (heading) {
      speaker = heading[1].replace(/[:：]$/, '').trim();
      continue;
    }
    const turn = line.match(/^((?:(?:화자|참석자|[Ss]peaker)\s*[^:：]{1,20}|상담원|상담자|상담사|상담직원|담당자|고객|직원|민원인|신청인|방문자))[:：]\s*(.*)$/);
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
  const farm = /농사|경작|농어민|농업|농민|경영체|경련체\s*등록/.test(context);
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
    included: s.primary_selected ?? !s.background_candidate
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
$('terms').oninput = invalidate;
$('clearAudio').onclick = () => {
  if (selectedAudio) savedAudio.splice(savedAudio.indexOf(selectedAudio), 1);
  selectedAudio = null;
  clearSession(false);
  if (savedAudio.length) showConsultation(savedAudio[0]);
};
$('reset').onclick = () => clearSession(true);
$('start').onclick = async () => {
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
      echoCancellation: false,
      noiseSuppression: false,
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
    saveConsultation();
    selectedAudio = null;
    releaseAudio();
    renderAudioShelf();
    for (const id of savedFields) $(id).checked = false;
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
      const audioFile = new Blob(chunks, {type});
      const duration = clock(Math.floor((Date.now() - started) / 1000));
      releaseAudio();
      updateButtons();
      if (!audioFile.size || audioFile.size > 20 * 1024 * 1024) {
        showConsultation(savedAudio[0]);
        return say('비어 있거나 20MB를 초과한 녹음은 보관할 수 없습니다.', true);
      }
      addAudio(audioFile, '', duration);
      say('상담을 보관했습니다. 확인 후 분석 시작을 누르세요.');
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
    say('상담 완료 후 분석 시작을 누르세요.');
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
  if (!serverCompatible) return say('화면과 서버 버전을 먼저 확인하세요.', true);
  if (authRequired && !authenticated) return say('체험 코드로 로그인하세요.', true);
  if (!blob) return say('먼저 마이크로 녹음하세요.', true);
  if (blob.size > 20 * 1024 * 1024) return say('20MB 이내로 녹음하세요.', true);
  clearDiagnostics();
  segments = [];
  invalidate();
  renderSegments();
  const version = epoch;
  controller = new AbortController();
  busy = true;
  updateButtons();
  const ext = uploadedExtension || (blob.type.includes('mp4') ? '.mp4' : blob.type.includes('ogg') ? '.ogg' : '.webm');
  say('음성을 전사하고 있습니다.', false, 0);
  try {
    const data = await readResponse(await fetch(uploadedExtension ? '/api/dev/transcribe' : '/api/transcribe', {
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
      if (data.primary_classified === false || data.partial_selection) $('selectedOnly').checked = false;
    }
    renderSegments();
    if (data.audio_quality) {
      const q = data.audio_quality;
      const warnings = [...(q.warnings || [])];
      $('qualityReport').textContent = `녹음 ${Math.round(q.duration_seconds)}초 · 용어 표기 보정 ${data.term_change_count||0}건\n` + warnings.join(' / ');
    }
    if (data.classification_status && data.classification_status !== 'classified') {
      const reasons = {
        length_limit: '역할 판정 분량 초과',
        incomplete_roles: '역할 판정 불완전',
        incomplete_response: '역할 판정 응답 잘림',
        invalid_response: '역할 판정 응답 형식 오류',
        upstream_error: '역할 판정 API 오류',
        timeout: '역할 판정 시간 초과',
        ambiguous: '주 상담 특정 어려움'
      };
      $('qualityReport').textContent += ' · ' + (reasons[data.classification_status] || '역할 판정 확인 필요');
    }
    say(data.warning);
    document.querySelectorAll('.steps span')[1].classList.add('active');
  } catch (e) {
    if (version === epoch && e.name !== 'AbortError') {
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
$('devAudio').onchange = () => {
  if (!devUploadEnabled || busy || preparing || recorder) return;
  const file = $('devAudio').files?.[0];
  if (!file) return;
  const ext = file.name.toLowerCase().match(/\.[a-z0-9]+$/)?.[0];
  if (!['.wav','.mp3','.m4a','.mp4','.webm','.ogg'].includes(ext) || !file.size || file.size > 20*1024*1024) {
    $('devAudio').value = '';
    return say('지원 음원 형식 및 20MB 제한을 확인하세요.', true);
  }
  saveConsultation();
  $('devAudio').value = '';
  addAudio(file, ext);
  say('음원을 보관했습니다. 분석 시작을 누르세요.');
};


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
  if (!transcript.trim()) return say('상담이력에 포함할 발언을 선택하세요.', true);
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
        visit_mode: 'auto',
        terms: $('terms').value,
        reviewed: true
      })
    }));
    if (version !== epoch) return;
      record = data.record;
    $('output').value = data.line;
    showDraftMeta(data.meta);
    medianPosition = null;
    applyMedian();
    $('evidence').replaceChildren();
    showHistoryEvidence([
      ...(data.review_items || []).map(item => ({
        label: item.text, evidence: item.evidence, original: item.original, reason: item.reason, review: true
      })),
      ...(data.evidence_entries || [])
        .filter(item => !(data.review_items || []).some(review => review.text === item.text))
        .map(item => ({label: item.text, evidence: item.evidence, scope: item.scope}))
    ]);
    const quotes = [...new Set(Object.values(data.evidence || {}).flat())];
    for (const quote of quotes) {
      const p = document.createElement('p');
      p.textContent = quote;
      $('evidence').append(p);
    }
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
renderSegments();
updateButtons();
refreshStatus();
refreshMicrophones();


const vm = require('node:vm'),
  fs = require('node:fs'),
  assert = require('node:assert/strict');
const ids = new Map();
class Element {
  constructor(tag = 'div') {
    this.tagName = tag;
    this.children = [];
    this.dataset = {};
    this.value = '';
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.textContent = '';
    this.classList = {
      toggle() {},
      add() {},
      remove() {}
    };
  }
  set id(v) {
    this._id = v;
    ids.set(v, this)
  }
  get id() {
    return this._id
  }
  append(...items) {
    this.children.push(...items)
  }
  replaceChildren(...items) {
    this.children = [...items]
  }
  querySelectorAll(tag) {
    return this.children.flatMap(x => x instanceof Element ? [...(x.tagName === tag ? [x] : []), ...x.querySelectorAll(tag)] : [])
  }
  setAttribute(name, value) {
    this[name] = value
  }
  removeAttribute(name) {
    delete this[name]
  }
  addEventListener(name, fn) {
    this['on' + name] = fn
  }
  pause() {}
  load() {}
  play() {
    return Promise.resolve()
  }
  scrollIntoView() {}
  select() {}
  focus() {}
  click() {
    return this.onclick?.()
  }
}
const html = fs.readFileSync('static/index.html', 'utf8');
for (const match of html.matchAll(/id="([^"]+)"/g)) {
  const e = new Element();
  e.id = match[1]
}
const $ = id => ids.get(id);
const rows = () => $('segmentList').children.filter(x => x.className?.startsWith('utterance-row'));
$('selectedOnly').checked = true;
let audioOptions = null;
let authenticated = false,
  stops = 0,
  lastConstraints, lastMediaOptions, lastRecorder, summaryPayload, pending = null,
  now = 0;
const intervals = new Map(),
  timeouts = new Map();
let counter = 0;
class FakeDate extends Date {
  static now() {
    return now
  }
}
const track = {
  stop() {
    stops++
  }
};
class Recorder {
  static isTypeSupported() {
    return true
  }
  constructor(stream, options) {
    this.state = 'inactive';
    this.mimeType = 'audio/webm';
    lastMediaOptions = options;
    lastRecorder = this;
  }
  start() {
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive';
    this.ondataavailable?.({
      data: new Blob(['recording'])
    });
    this.onstop?.()
  }
}
const turns = [
  ['화자 1', '주 상담 안내'],
  ['화자 2', '자동이체 문의'],
  ['화자 1', '잘못 묶인 옆자리 말'],
  ['화자 3', '번호표 안내'],
  ['화자 4', '옆자리 4'],
  ['화자 5', '옆자리 5'],
  ['화자 6', '옆자리 6'],
  ['화자 7', '옆자리 7'],
  ['화자 8', '분류되지 않았지만 남겨야 할 발언']
].map(([speaker, text], id) => ({
  id,
  speaker,
  speaker_unassigned: speaker === '화자 8',
  background_candidate: speaker === '화자 4',
  primary_selected: speaker === '화자 4' ? false : undefined,
  text,
  start: id,
  end: id + .8
}));
const fields = {
  visit_status: '확인 필요',
  request: '자동이체 문의',
  action: '안내',
  category: '납부',
  follow_up: '확인 필요',
  uncertainties: '확인 필요'
};
const sandbox = {
  console,
  Blob,
  AbortController,
  URL,
  Date: FakeDate,
  Map,
  Set,
  JSON,
  encodeURIComponent,
  MediaRecorder: Recorder,
  setTimeout: (fn, ms) => {
    const id = ++counter;
    timeouts.set(id, {
      fn,
      ms
    });
    return id
  },
  clearTimeout: id => timeouts.delete(id),
  setInterval: (fn, ms) => {
    const id = ++counter;
    intervals.set(id, {
      fn,
      ms
    });
    return id
  },
  clearInterval: id => intervals.delete(id),
  document: {
    getElementById: id => ids.get(id),
    createElement: tag => new Element(tag),
    createTextNode: text => text,
    querySelectorAll: () => [new Element(), new Element(), new Element()]
  },
  navigator: {
    mediaDevices: {
      getUserMedia: async options => {
        lastConstraints = options;
        return {
          getTracks: () => [track]
        }
      }
    },
    clipboard: {
      writeText: async () => {}
    }
  },
  window: {
    MediaRecorder: Recorder,
    addEventListener() {}
  },
  fetch: async (url, options) => {
    if (url === '/api/status') return {
      ok: true,
      json: async () => ({
        version: '1.7.0',
        build: 'release',
        assets_ready: true,
        auth_required: true,
        authenticated,
        configured: true,
        access_role: 'developer', dev_upload_enabled: authenticated
      })
    };
    if (url === '/api/login') {
      authenticated = true;
      return {
        ok: true,
        json: async () => ({
          ok: true
        })
      }
    };
    if (url === '/api/transcribe' || url === '/api/dev/transcribe') {
      audioOptions = options;
      if (pending) return pending.promise;
      return {
        ok: true,
        json: async () => ({
          segments: turns,
          model: 'diarize',
          warning: '확인',
          audio_quality: {
            duration_seconds: 9,
            gain_db: 12,
            warnings: []
          }
        })
      }
    };
    if (url === '/api/summary') {
      summaryPayload = JSON.parse(options.body);
      return {
        ok: true,
        json: async () => ({
          record: fields,
          line: '본인내방 / 자동이체 문의 / 새 계좌 출금일 확인 필요 / 확인 후 전화 예정 / 납부\n\n#납부상담 #지역임의납부',
          evidence: {},
          review_items: [{text: '새 계좌 출금일 확인 필요', evidence: ['직원: <b>원문 그대로</b>']}],
          evidence_entries: [{text: '확인 후 전화 예정', evidence: ['직원: 확인 후 전화 예정']}],
          warnings: [],
          meta: {version: '1.7.0', build: 'release', model: 'gpt-4o-mini', prompt_version: 'ab12cd34', generated_at: '2026-12-14 23:40'},
          visit_basis: 'default',
          classifications: [{
            id: 'payment-local-voluntary',
            group_tag: '#납부상담',
            tag: '#지역임의납부',
            label: '지역/임의납부',
            evidence: ['화자 2: 자동이체 문의']
          }]
        })
      }
    };
    throw Error('unexpected endpoint');
  }
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('static/app.js', 'utf8'), sandbox);
(async () => {
  await new Promise(setImmediate);
  for (const id of ['consent', 'keepAudio', 'review', 'recordNote', 'demo', 'audio', 'download', 'audioProfile', 'transcriptionMode', 'browserNoise']) assert.equal(ids.has(id), false);
  $('accessCode').value = 'test-only';
  await $('loginForm').onsubmit({
    preventDefault() {}
  });
  const toast = [...timeouts.values()].find(t => t.ms === 3000);
  assert.ok(toast);
  toast.fn();
  assert.equal($('status').hidden, true);
  assert.equal(ids.has('consultationCategory'), false);
  $('complaint').checked = true;
  $('complaint').onchange();
  assert.equal(ids.has('hashtagTab'), false);
  $('micDevice').value = 'near-mic';
  await $('start').click();
  assert.equal(lastConstraints.audio.deviceId.exact, 'near-mic');
  assert.equal(lastConstraints.audio.echoCancellation, false);
  assert.equal(lastConstraints.audio.noiseSuppression, false);
  assert.equal(lastMediaOptions.audioBitsPerSecond, 64000);
  assert.equal($('complaint').disabled, true);
  $('stop').click();
  assert.equal($('audioPreview').hidden, false);
  assert.equal(audioOptions, null);
  assert.equal($('audioShelf').querySelectorAll('input').length, 1);
  assert.equal($('audioShelf').querySelectorAll('input')[0].checked, true);
  $('complaint').checked = true;
  $('complaint').onchange();
  await $('transcribe').click();
  assert.equal('X-Consultation-Category' in audioOptions.headers, false);
  assert.equal($('speakers').querySelectorAll('input').length, 7);
  assert.equal(rows().length, turns.length - 1);
  assert.doesNotMatch($('transcript').value, /옆자리 4/);
  assert.match($('reviewItems').textContent, /옆자리 대화 추정 1개 제외/);
  const choose = (name, included = true) => {
    const checkbox = $('speakers').querySelectorAll('input').find(x => x.value === name);
    checkbox.checked = included;
    checkbox.onchange();
  };
  choose('화자 4');
  assert.match($('transcript').value, /옆자리 4/);
  for (const n of [3,4,5,6,7]) choose('화자 ' + n, false);
  assert.equal(rows().length, 4);
  assert.match($('selectionCount').textContent, /화자 2명/);
  assert.equal(ids.has('date'), false);
  assert.equal(ids.has('fields'), false);
  let check = rows()[2].children[0];
  check.checked = false;
  check.onchange();
  assert.match($('transcript').value, /주 상담 안내/);
  assert.doesNotMatch($('transcript').value, /잘못 묶인/);
  const side = $('speakers').querySelectorAll('input').find(x => x.value === '화자 4');
  side.checked = false;
  side.onchange();
  $('medianConfirmed').checked = true;
  $('medianConfirmed').onchange();
  await $('summarize').click();
  assert.match($('output').value, /중위수 기준으로 가입 처리/);
  const evidencePanel = $('historyEvidence');
  assert.equal(evidencePanel.hidden, true);
  const chip = text => $('historyItems').children.find(x => x.dataset?.text === text);
  assert.equal($('historyItems').children.filter(x => x.tagName === 'button').length, 6);
  assert.match(chip('새 계좌 출금일 확인 필요').className, /review/);
  chip('새 계좌 출금일 확인 필요').click();
  assert.equal(evidencePanel.hidden, false);
  assert.equal(evidencePanel.children[0].textContent, '새 계좌 출금일 확인 필요');
  assert.equal(evidencePanel.children[1].textContent, '직원: <b>원문 그대로</b>');
  chip('확인 후 전화 예정').click();
  assert.equal(evidencePanel.children[1].textContent, '직원: 확인 후 전화 예정');
  chip('확인 후 전화 예정').click();
  assert.equal(evidencePanel.hidden, true);
  assert.equal($('historyTags').textContent, '#납부상담 #지역임의납부');
  assert.equal($('draftMeta').textContent, '생성 2026-12-14 23:40 · gpt-4o-mini · 프롬프트 ab12cd34 · v1.7.0');
  assert.equal($('historyEditor').hidden, true);
  $('edit').click();
  assert.equal($('historyEditor').hidden, false);
  assert.equal($('historyView').hidden, true);
  assert.equal($('edit').textContent, '수정 완료');
  const beforeEdit = $('output').value;
  $('output').value = beforeEdit.replace('확인 후 전화 예정', '내일 전화 안내');
  $('output').oninput();
  $('edit').click();
  assert.equal($('historyView').hidden, false);
  chip('내일 전화 안내').click();
  assert.match(evidencePanel.children[1].textContent, /연결된 근거 발언이 없습니다/);
  $('output').value = beforeEdit;
  $('output').oninput();
  assert.match(summaryPayload.transcript, /주 상담 안내/);
  assert.match(summaryPayload.transcript, /화자 미분류: 분류되지 않았지만 남겨야 할 발언/);
  assert.doesNotMatch(summaryPayload.transcript, /잘못 묶인|옆자리 4/);
  assert.equal('demo' in summaryPayload, false);
  assert.match($('output').value, /자동이체/);
  assert.doesNotMatch($('output').value, /민원요지:|상담일시:/);
  assert.equal('consultation_at' in summaryPayload, false);
  assert.equal(summaryPayload.visit_mode, 'auto');
  assert.equal('category_id' in summaryPayload, false);
  assert.equal(summaryPayload.is_complaint, true);
  assert.equal($('historyPanel').hidden, false);
  assert.match($('output').value, /\n\n#납부상담 #지역임의납부/);
  assert.equal(ids.has('hashtagPanel'), false);
  assert.equal(ids.has('visitMode'), false);
  rows()[1].children[1].click();
  assert.equal($('audioPreview').currentTime, 1);
  $('selectNone').click();
  assert.equal($('transcript').value, '');
  assert.equal($('summarize').disabled, true);
  $('selectAll').click();
  let resolve;
  pending = {
    promise: new Promise(r => resolve = r)
  };
  const wait = $('transcribe').click();
  $('clearAudio').click();
  resolve({
    ok: true,
    json: async () => ({
      segments: turns,
      warning: 'late'
    })
  });
  await wait;
  pending = null;
  assert.equal($('transcript').value, '');
  assert.equal($('audioPreview').hidden, true);
  assert.equal(rows().length, 0);
  await $('start').click();
  now = 900000;
  for (const t of [...intervals.values()])
    if (t.ms === 500) t.fn();
  assert.equal(lastRecorder.state, 'inactive');
  $('clearAudio').click();
  assert.ok(stops > 0);
  assert.equal($('stop').disabled, true);
  // A pasted legacy transcript gets utterance cards without a paid audio request.
  $('pasteTranscript').value = '화자 A: 자동이체를 원해요.\n화자 B: 안내드릴게요.\n화자 B: 옆자리 말입니다.';
  $('loadTranscript').click();
  choose('화자 A');
  choose('화자 B');
  assert.equal(rows().length, 3);
  assert.match($('selectionCount').textContent, /화자 2명/);
  const exclude = rows()[2].children[0];
  exclude.checked = false;
  exclude.onchange();
  assert.doesNotMatch($('transcript').value, /옆자리/);
  assert.match($('transcript').value, /자동이체/);
  await $('summarize').click();
  assert.doesNotMatch(summaryPayload.transcript, /옆자리/);
  $('reset').click();
  assert.equal($('pasteTranscript').value, '');
  assert.equal($('complaint').checked, false);
  assert.equal($('devUpload').hidden, false);
  const file = new Blob(['fixture'], {type:'audio/wav'});
  file.name = 'sample.wav';
  $('devAudio').files = [file];
  $('devAudio').onchange();
  assert.equal($('transcribe').disabled, false);
  await $('transcribe').click();
  assert.equal(audioOptions.headers['X-Audio-Extension'], '.wav');
  $('output').value = '임의가입 처리 / 96,230원 / 119개월';
  $('output').oninput();
  assert.equal($('medianConfirmed').hidden, false);
  assert.equal($('outputPreview').querySelectorAll('strong').length, 2);
  $('medianConfirmed').checked = true;
  $('medianConfirmed').onchange();
  assert.match($('output').value, /^중위수 기준으로 임의가입 처리/);
  $('medianConfirmed').checked = false;
  $('medianConfirmed').onchange();
  assert.match($('output').value, /^임의가입 처리/);
  const priorAudio = audioOptions.body;
  const secondFile = new Blob(['second'], {type: 'audio/mp4'});
  secondFile.name = 'second.m4a';
  $('devAudio').files = [secondFile];
  $('devAudio').onchange();
  const choices = $('audioShelf').querySelectorAll('input');
  assert.equal(choices.length, 2);
  assert.equal(choices[0].checked, true);
  assert.equal(choices[1].checked, false);
  choices[1].checked = true;
  choices[1].onchange();
  assert.match($('output').value, /^임의가입 처리/);
  await $('transcribe').click();
  assert.equal(audioOptions.body, priorAudio);
  $('reset').click();
  assert.equal($('audioShelf').querySelectorAll('input').length, 0);
  $('pasteTranscript').value = '화자 A: 경련체 등록하셨나요?';
  $('loadTranscript').click();
  const corrected = rows()[0].querySelectorAll('span').find(mark => mark.className === 'term-corrected');
  assert.equal(corrected.textContent, '경영체');
  assert.match($('transcript').value, /경영체 등록/);
  console.log('PASS: login toast, removed controls, 7 speakers, individual exclusion, summary payload, segment replay, pending deletion, 15-minute cap, removed category control, complaint flag, source-backed hashtag selection');
})().catch(e => {
  console.error(e);
  process.exitCode = 1
});


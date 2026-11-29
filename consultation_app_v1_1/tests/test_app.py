import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from app import app, mask_pii

class FlowTests(unittest.TestCase):
    @staticmethod
    def wav():
        import io,wave
        output=io.BytesIO()
        with wave.open(output,'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\x00\x00'*1600)
        return output.getvalue()
    def setUp(self): self.client=TestClient(app)
    def test_mask(self):
        result=mask_pii('홍길동 010-1234-5678 900101-1234567 hello@example.com','홍길동')
        for term in ['홍길동','010-1234','900101','hello@']: self.assertNotIn(term,result)
    def test_demo_without_api(self):
        with patch('app.api_call',new_callable=AsyncMock) as api:
            r=self.client.post('/api/transcribe',headers={'x-demo':'true'})
            self.assertEqual(r.status_code,200)
            self.assertNotIn('010-1234',r.json()['transcript'])
            s=self.client.post('/api/summary',json={'transcript':r.json()['transcript'],'demo':True,'reviewed':True})
            self.assertEqual(s.status_code,200); self.assertIn(' / ',s.json()['line']);api.assert_not_called()
    def test_consent_and_review_required(self):
        self.assertEqual(self.client.post('/api/transcribe',content=b'abc').status_code,400)
        self.assertEqual(self.client.post('/api/summary',json={'transcript':'대화'}).status_code,400)
    def test_mask_before_summary_api(self):
        record={k:'확인 필요' for k in ['visit_status','request','action','category','follow_up','uncertainties']}
        import json
        response={'choices':[{'finish_reason':'stop','message':{'content':json.dumps({'record':record,'evidence':{k:[] for k in record}})}}]}
        with patch('app.api_call',new_callable=AsyncMock,return_value=response) as api:
            r=self.client.post('/api/summary',json={'transcript':'화자 A: 홍길동 010-1234-5678','terms':'홍길동','reviewed':True})
            self.assertEqual(r.status_code,200)
            sent=api.call_args.args[0]['messages'][1]['content']
            self.assertNotIn('홍길동',sent);self.assertNotIn('010-1234',sent)
    def test_unfinished_response_rejected(self):
        with patch('app.api_call',new_callable=AsyncMock,return_value={'choices':[{'finish_reason':'length','message':{'content':'화자 A: 일부'}}]}):
            r=self.client.post('/api/transcribe',content=self.wav(),headers={'x-consent':'true','x-audio-extension':'.wav'})
            self.assertEqual(r.status_code,502)
    def test_no_foreign_origin(self):
        self.assertEqual(self.client.post('/api/summary',headers={'origin':'https://example.com'},json={}).status_code,403)
    def test_invalid_audio_has_specific_error(self):
        with patch('app.api_call',new_callable=AsyncMock) as api:
            r=self.client.post('/api/transcribe',content=b'not audio',headers={'x-consent':'true','x-audio-extension':'.m4a'})
            self.assertEqual(r.status_code,400)
            self.assertIn('AUDIO_DECODE',r.json()['detail']);api.assert_not_called()
    def test_m4a_seekable_memory_conversion(self):
        import av,io,wave
        output=io.BytesIO()
        # M4A/MP4 container has its index written at the end, like common phone recordings.
        with av.open(output,'w',format='mp4') as container:
            stream=container.add_stream('aac',rate=16000)
            for i in range(3):
                frame=av.AudioFrame(format='s16',layout='mono',samples=1024)
                frame.sample_rate=16000;frame.pts=i*1024
                for plane in frame.planes: plane.update(bytes(plane.buffer_size))
                for packet in stream.encode(frame): container.mux(packet)
            for packet in stream.encode(None): container.mux(packet)
        from app import normalize_audio
        converted=normalize_audio(output.getvalue())
        with wave.open(io.BytesIO(converted)) as wav:
            self.assertEqual(wav.getframerate(),16000);self.assertGreater(wav.getnframes(),0)
        with patch('app.api_call',new_callable=AsyncMock,return_value={'choices':[{'finish_reason':'stop','message':{'content':'화자 A: 안녕하세요'}}]}) as api:
            r=self.client.post('/api/transcribe',content=output.getvalue(),headers={'x-consent':'true','x-audio-extension':'.m4a'})
            self.assertEqual(r.status_code,200)
            self.assertEqual(api.call_args.args[0]['messages'][0]['content'][1]['input_audio']['format'],'wav')
    def test_json_transcript_envelope(self):
        from app import normalize_transcript
        self.assertEqual(normalize_transcript('{"transcription":"화자 A: 안녕하세요\\n화자 B: 네"}'), '화자 A: 안녕하세요\n화자 B: 네')
        self.assertEqual(normalize_transcript('```json\n{"text":"화자 A: 안내"}\n```'),'화자 A: 안내')
    def test_unsupported_envelope_rejected(self):
        from app import normalize_transcript
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):normalize_transcript('{"other":"not a transcript"}')
    def test_missing_evidence_becomes_unknown(self):
        from app import checked_record,FIELDS
        source='화자 A: 번호표 2번을 뽑고 다른 창구로 가세요.'
        record={k:'본인 내방' for k in FIELDS};record['action']='번호표 2번 및 다른 창구 안내'
        evidence={k:[] for k in FIELDS};evidence['action']=[source];evidence['request']=['존재하지 않는 문장']
        out,quotes,warnings=checked_record({'record':record,'evidence':evidence},source,'')
        self.assertEqual(out['visit_status'],'확인 필요');self.assertEqual(out['request'],'확인 필요')
        self.assertIn('2번',out['action']);self.assertTrue(warnings)
        self.assertEqual(quotes['request'],[])
    def test_demo_audio_rejected(self):
        r=self.client.post('/api/transcribe',content=self.wav(),headers={'x-demo':'true'})
        self.assertEqual(r.status_code,400)
    def test_five_minute_limit(self):
        import io,wave
        from app import normalize_audio
        from fastapi import HTTPException
        output=io.BytesIO()
        with wave.open(output,'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(bytes(301*16000*2))
        with self.assertRaises(HTTPException) as error:normalize_audio(output.getvalue())
        self.assertIn('AUDIO_TOO_LONG',error.exception.detail)

    def test_frontend(self):
        r=self.client.get('/');self.assertEqual(r.status_code,200);self.assertIn('no-store',r.headers['cache-control'])
        self.assertEqual(self.client.get('/static/app.js').status_code,200)

if __name__=='__main__': unittest.main()

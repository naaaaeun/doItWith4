import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from app import app, mask_pii

class FlowTests(unittest.TestCase):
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
        response={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(record)}}]}
        with patch('app.api_call',new_callable=AsyncMock,return_value=response) as api:
            r=self.client.post('/api/summary',json={'transcript':'화자 A: 홍길동 010-1234-5678','terms':'홍길동','reviewed':True})
            self.assertEqual(r.status_code,200)
            sent=api.call_args.args[0]['messages'][1]['content']
            self.assertNotIn('홍길동',sent);self.assertNotIn('010-1234',sent)
    def test_unfinished_response_rejected(self):
        with patch('app.api_call',new_callable=AsyncMock,return_value={'choices':[{'finish_reason':'length','message':{'content':'화자 A: 일부'}}]}):
            r=self.client.post('/api/transcribe',content=b'RIFF-test',headers={'x-consent':'true','x-audio-extension':'.wav'})
            self.assertEqual(r.status_code,502)
    def test_no_foreign_origin(self):
        self.assertEqual(self.client.post('/api/summary',headers={'origin':'https://example.com'},json={}).status_code,403)
    def test_frontend(self):
        r=self.client.get('/');self.assertEqual(r.status_code,200);self.assertIn('no-store',r.headers['cache-control'])
        self.assertEqual(self.client.get('/static/app.js').status_code,200)

if __name__=='__main__': unittest.main()

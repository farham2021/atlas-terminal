"""Synthetic archive fixtures exercise provenance guards; never market evidence."""
import base64,copy,datetime as dt,gzip,hashlib,io,json,tempfile,unittest,zipfile
from pathlib import Path
from scripts.verify_okx_funding_cohort import verify

class FundingArchiveTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.pack={'captured_at':'2026-12-20T09:45:00+00:00','sources':{},'rates':{f+'-USDT':{} for f in ('BTC','ETH','SOL')}}
  cls.archives={f:[] for f in cls.pack['rates']};tz=dt.timezone(dt.timedelta(hours=8))
  def source(url,raw):
   cls.pack['sources'][url]={'sha256':hashlib.sha256(raw).hexdigest(),'raw_b64':base64.b64encode(raw).decode()}
  for k in range(18):
   year=2025+(5+k)//12;month=(5+k)%12+1
   for family in cls.pack['rates']:
    name=f'{family}-SWAP-fundingrates-{year:04}-{month:02}'
    url=f'https://static.okx.com/cdn/okex/traderecords/swaprates/monthly/{year:04}{month:02}/{name}.zip?v=1001'
    start=int(dt.datetime(year,month,1,tzinfo=tz).timestamp()*1000)
    csv='instrument_name,funding_rate,funding_time\r\n'
    for i,rate in enumerate(('0','-0.0001','0.0002')):
     t=start+i*28800000;cls.pack['rates'][family][str(t)]=rate
     csv+=f'{family}-SWAP,{rate},{t}\r\n'
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:z.writestr(name+'.csv',csv)
    source(url,buf.getvalue());cls.archives[family].append(url)
  for batch in range(2):
   details=[{'instType':'SWAP','instFamily':f,'groupDetails':[{'url':u} for u in us[batch*9:(batch+1)*9]]} for f,us in cls.archives.items()]
   source(f'https://www.okx.com/api/v5/public/market-data-history?module=3&instType=SWAP&dateAggrType=monthly&batch={batch}',json.dumps({'code':'0','data':[{'dateAggrType':'monthly','details':details}]}).encode())
  for family,rows in cls.pack['rates'].items():
   events=[{'instId':family+'-SWAP','instType':'SWAP','fundingTime':t,'realizedRate':v,'fundingRate':'0.99'} for t,v in list(rows.items())[-3:]]
   source(f'https://www.okx.com/api/v5/public/funding-rate-history?instId={family}-SWAP',json.dumps({'code':'0','data':events}).encode())
 def run_pack(self,pack):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'fixture.json.gz';p.write_bytes(gzip.compress(json.dumps(pack).encode()))
   return verify(p)
 def alter(self,match,mutate):
  pack=copy.deepcopy(self.pack);url=next(u for u in pack['sources'] if match in u)
  raw=mutate(base64.b64decode(pack['sources'][url]['raw_b64']))
  pack['sources'][url]={'sha256':hashlib.sha256(raw).hexdigest(),'raw_b64':base64.b64encode(raw).decode()}
  return pack
 def test_valid_offline_retains_zero_and_reports_actual_gaps(self):
  report=self.run_pack(self.pack)
  self.assertEqual(report['monthly_archives'],54)
  self.assertEqual(report['api_archive_overlap_events'],{f:3 for f in self.pack['rates']})
  self.assertEqual(report['families']['BTC-USDT']['events'],54)
  self.assertGreater(report['families']['BTC-USDT']['observed_max_gap_hours'],8)
  self.assertEqual(report['status'],'FROZEN_VERIFIED_NOT_REFRESHED')
  self.assertFalse(report['funding_cash_verified']);self.assertFalse(report['oos_accepted'])
 def test_hash_mutation_rejected(self):
  p=copy.deepcopy(self.pack);next(iter(p['sources'].values()))['sha256']='0'*64
  with self.assertRaisesRegex(ValueError,'raw hash'):self.run_pack(p)
 def test_manifest_missing_archive_rejected(self):
  def remove(raw):
   j=json.loads(raw);j['data'][0]['details'][0]['groupDetails'].pop();return json.dumps(j).encode()
  with self.assertRaises(ValueError):self.run_pack(self.alter('market-data-history?',remove))
 def test_predicted_rate_cannot_replace_actual_zero(self):
  def remove(raw):
   j=json.loads(raw);j['data'][0].pop('realizedRate');return json.dumps(j).encode()
  with self.assertRaises(KeyError):self.run_pack(self.alter('funding-rate-history?',remove))
 def test_wrong_contract_rejected_even_with_valid_hash(self):
  def change(raw):
   j=json.loads(raw);j['data'][0]['instId']='ETH-USDT-SWAP';return json.dumps(j).encode()
  with self.assertRaises(ValueError):self.run_pack(self.alter('funding-rate-history?',change))
 def test_wrong_archive_host_rejected(self):
  p=copy.deepcopy(self.pack);u=next(iter(p['sources']));p['sources'][u.replace('static.okx.com','evil.example')]=p['sources'].pop(u)
  with self.assertRaises(ValueError):self.run_pack(p)
 def test_capture_before_actual_event_rejected(self):
  p=copy.deepcopy(self.pack);p['captured_at']='2025-01-01T00:00:00+00:00'
  with self.assertRaisesRegex(ValueError,'future actual rate'):self.run_pack(p)
 def test_path_entry_rejected_without_extracting(self):
  def change(raw):
   src=zipfile.ZipFile(io.BytesIO(raw));buf=io.BytesIO()
   with zipfile.ZipFile(buf,'w') as z:z.writestr('../outside.csv',src.read(src.namelist()[0]))
   return buf.getvalue()
  with self.assertRaises(ValueError):self.run_pack(self.alter('.zip?',change))

if __name__=='__main__':unittest.main()

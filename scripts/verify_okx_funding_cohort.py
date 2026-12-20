"""Read-only verifier for a frozen official OKX funding cohort; not strategy acceptance.

Input stays local. Only hashes, coverage and optional official-download comparisons
are written to the report. Does not calculate funding cash or alter any journal.
"""
import base64, calendar, csv, datetime as dt, gzip, hashlib, io, json, re, urllib.parse, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

def verify(input_path, fresh_downloads=False):
    UTC = dt.timezone.utc
    TZ = dt.timezone(dt.timedelta(hours=8))
    path = Path(input_path)
    packed = path.read_bytes()
    if not len(packed) <= 25000000:
        raise ValueError('compressed input limit')
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as gz:
        expanded = gz.read(25000001)
    if not len(expanded) <= 25000000:
        raise ValueError('expanded input limit')
    data = json.loads(expanded)
    captured = dt.datetime.fromisoformat(data['captured_at'])
    if not captured.tzinfo is not None:
        raise ValueError('capture timezone')
    rates = {k: {} for k in data['rates']}
    archive_urls = set()
    listed = set()
    hashes = {}
    overlaps = {}
    for url, item in data['sources'].items():
        raw = base64.b64decode(item['raw_b64'], validate=True)
        if not hashlib.sha256(raw).hexdigest() == item['sha256']:
            raise ValueError('raw hash')
        hashes[url] = item['sha256']
        u = urllib.parse.urlsplit(url)
        if not (u.scheme == 'https' and u.hostname in ('www.okx.com', 'static.okx.com') and (not u.username) and (not u.fragment)):
            raise ValueError('FUNDING_ARCHIVE_VALIDATION')
        if u.path == '/api/v5/public/market-data-history':
            if not u.hostname == 'www.okx.com':
                raise ValueError('manifest host')
            q = urllib.parse.parse_qs(u.query)
            if not (q['module'] == ['3'] and q['instType'] == ['SWAP'] and (q['dateAggrType'] == ['monthly'])):
                raise ValueError('FUNDING_ARCHIVE_VALIDATION')
            obj = json.loads(raw)
            if not obj['code'] == '0':
                raise ValueError('FUNDING_ARCHIVE_VALIDATION')
            for group in obj['data']:
                if not group['dateAggrType'] == 'monthly':
                    raise ValueError('FUNDING_ARCHIVE_VALIDATION')
                for detail in group['details']:
                    if not (detail['instType'] == 'SWAP' and detail['instFamily'] in rates):
                        raise ValueError('FUNDING_ARCHIVE_VALIDATION')
                    for row in detail['groupDetails']:
                        listed.add(row['url'])
        elif u.path.endswith('.zip'):
            if not u.hostname == 'static.okx.com':
                raise ValueError('archive host')
            m = re.fullmatch('/cdn/okex/traderecords/swaprates/monthly/(\\d{6})/((BTC|ETH|SOL)-USDT)-SWAP-fundingrates-(\\d{4})-(\\d{2})\\.zip', u.path)
            if not m:
                raise ValueError('archive identity')
            family = m[2]
            year = int(m[4])
            month = int(m[5])
            if not (m[1] == f'{year:04}{month:02}' and family in rates):
                raise ValueError('FUNDING_ARCHIVE_VALIDATION')
            lo = int(dt.datetime(year, month, 1, tzinfo=TZ).timestamp() * 1000)
            end = dt.datetime(year + int(month == 12), month % 12 + 1, 1, tzinfo=TZ)
            hi = int(end.timestamp() * 1000)
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                infos = z.infolist()
                if not (len(infos) == 1 and infos[0].filename == u.path.rsplit('/', 1)[1][:-4] + '.csv' and (infos[0].file_size < 2000000)):
                    raise ValueError('FUNDING_ARCHIVE_VALIDATION')
                text = z.read(infos[0]).decode('utf-8-sig')
                reader = csv.DictReader(io.StringIO(text))
                if not reader.fieldnames == ['instrument_name', 'funding_rate', 'funding_time']:
                    raise ValueError('FUNDING_ARCHIVE_VALIDATION')
                previous = None
                for row in reader:
                    t = int(row['funding_time'])
                    value = Decimal(row['funding_rate'])
                    if not (row['instrument_name'] == family + '-SWAP' and lo <= t < hi and (previous is None or t > previous) and value.is_finite() and (abs(value) <= 1)):
                        raise ValueError('FUNDING_ARCHIVE_VALIDATION')
                    if not t not in rates[family]:
                        raise ValueError('FUNDING_ARCHIVE_VALIDATION')
                    rates[family][t] = value
                    previous = t
            archive_urls.add(url)
        elif u.path != '/api/v5/public/funding-rate-history':
            raise AssertionError('unexpected source')
    if not (archive_urls == listed and len(archive_urls) == 54):
        raise ValueError('FUNDING_ARCHIVE_VALIDATION')
    for url, item in data['sources'].items():
        if urllib.parse.urlsplit(url).path != '/api/v5/public/funding-rate-history':
            continue
        obj = json.loads(base64.b64decode(item['raw_b64']))
        if not obj['code'] == '0':
            raise ValueError('FUNDING_ARCHIVE_VALIDATION')
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        family = q['instId'][0].removesuffix('-SWAP')
        count = 0
        for row in obj['data']:
            if not urllib.parse.urlsplit(url).hostname == 'www.okx.com':
                raise ValueError('API host')
            if not (row['instId'] == family + '-SWAP' and row['instType'] == 'SWAP'):
                raise ValueError('FUNDING_ARCHIVE_VALIDATION')
            t = int(row['fundingTime'])
            value = Decimal(row['realizedRate'])
            if not t <= int(captured.timestamp() * 1000):
                raise ValueError('future actual rate')
            if not (value.is_finite() and abs(value) <= 1):
                raise ValueError('FUNDING_ARCHIVE_VALIDATION')
            if t in rates[family]:
                if not rates[family][t] == value:
                    raise ValueError('FUNDING_ARCHIVE_VALIDATION')
                count += 1
            rates[family][t] = value
        if not count >= 3:
            raise ValueError('FUNDING_ARCHIVE_VALIDATION')
        overlaps[family] = count
    for family, rows in rates.items():
        if not rows == {int(t): Decimal(v) for t, v in data['rates'][family].items()}:
            raise ValueError('aggregate mismatch')

    def refresh(url):
        request = urllib.request.Request(url, headers={'User-Agent': 'ATLAS-Research/2.0'})
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                if not urllib.parse.urlsplit(response.url).hostname == 'static.okx.com':
                    raise ValueError('FUNDING_ARCHIVE_VALIDATION')
                body = response.read(2000001)
                if not len(body) <= 2000000:
                    raise ValueError('FUNDING_ARCHIVE_VALIDATION')
            actual = hashlib.sha256(body).hexdigest()
            return {'url': url, 'sha256': actual, 'status': 'MATCH' if actual == hashes[url] else 'MISMATCH'}
        except Exception as error:
            return {'url': url, 'status': 'UNAVAILABLE', 'error': type(error).__name__}
    fresh = []
    if fresh_downloads:
        with ThreadPoolExecutor(max_workers=3) as executor:
            fresh = list(executor.map(refresh, sorted(archive_urls)))
    report = {'schema': 'ATLAS_OFFICIAL_FUNDING_ARCHIVE_AUDIT_V1', 'verified_at': dt.datetime.now(UTC).isoformat(), 'capture_at': data['captured_at'], 'input_gzip_sha256': hashlib.sha256(packed).hexdigest(), 'frozen_sources': len(data['sources']), 'monthly_archives': len(archive_urls), 'manifest_archive_set_match': True, 'raw_hashes_verified': len(hashes), 'api_archive_overlap_events': overlaps, 'fresh_official_downloads': fresh, 'families': {}, 'funding_cash_verified': False, 'canonical_strategy_validated': False, 'oos_accepted': False, 'production_parameter_changes': False, 'scope': 'Read-only rate-source provenance and observed timestamp coverage. Hashes are integrity checks, not publisher signatures. No settlement mark prices, fills, Funding cash, PnL or strategy performance is inferred.'}
    for family, rows in rates.items():
        ts = sorted(rows)
        gaps = [b - a for a, b in zip(ts, ts[1:])]
        report['families'][family] = {'events': len(rows), 'first_at': dt.datetime.fromtimestamp(ts[0] / 1000, UTC).isoformat(), 'last_at': dt.datetime.fromtimestamp(ts[-1] / 1000, UTC).isoformat(), 'observed_min_gap_hours': min(gaps) / 3600000, 'observed_max_gap_hours': max(gaps) / 3600000, 'timestamp_gaps_not_8h': sum((x != 28800000 for x in gaps)), 'rates_sha256': hashlib.sha256(json.dumps([[t, str(rows[t])] for t in ts], separators=(',', ':')).encode()).hexdigest()}
    report['fresh_download_matches'] = sum((x['status'] == 'MATCH' for x in fresh))
    report['status'] = 'VERIFIED_RATE_ARCHIVE_ONLY' if report['fresh_download_matches'] == 54 else 'FROZEN_VERIFIED_FRESH_DOWNLOAD_PARTIAL' if fresh_downloads else 'FROZEN_VERIFIED_NOT_REFRESHED'
    return report

if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True)
    parser.add_argument('--output',required=True)
    parser.add_argument('--fresh-downloads',action='store_true')
    args=parser.parse_args()
    report=verify(args.input,args.fresh_downloads)
    Path(args.output).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='fresh_official_downloads'},indent=2))

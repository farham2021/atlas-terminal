"""Bounded wait for a fresh upstream artifact; no relaxed freshness or hash gate."""
import argparse,subprocess,time
from datetime import datetime
from pathlib import Path
from atlas_core import utc_now
from atlas.research.market_shadow_fast import read_broad

# The broad publisher can finish after the first four reads during a cold recovery.
# Only verified, time-expired snapshots qualify for the two later rechecks.
DELAYS = (15, 30, 60, 45, 45)


def acquire(load,clock=utc_now,sleep=time.sleep):
    for attempt in range(len(DELAYS)+1):
        try:
            raw=load()
            now=clock()
            data=read_broad(raw,now)
            if datetime.fromisoformat(data['generated_at'].replace('Z','+00:00'))>now:
                raise ValueError('broad future')
            return raw,attempt+1
        except ValueError as error:
            if str(error)!='broad stale':raise
        except (OSError,subprocess.SubprocessError):
            if attempt>=3:break
        if attempt<len(DELAYS):sleep(DELAYS[attempt])
    raise ValueError('BROAD_INPUT_UNAVAILABLE_AFTER_BOUNDED_WAIT')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);args=parser.parse_args()
    def load():
        subprocess.run(['git','fetch','--depth=1','origin','atlas-market-shadow'],check=True,timeout=10,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        return subprocess.check_output(['git','show','FETCH_HEAD:latest.json'],timeout=5)
    raw,attempts=acquire(load)
    Path(args.output).write_bytes(raw)
    print('RADAR_INPUT_VERIFIED attempts='+str(attempts))
if __name__=='__main__':main()

import unittest
from atlas.research.market_shadow_ext import gate_trade_rows, checked_trades
class GateTimestampUnits(unittest.TestCase):
    def row(self):
        return dict(id=1,create_time=1797341974.871,create_time_ms=1797341974.871,price="45705.1",size=300)
    def test_seconds_alias_and_native_milliseconds_match(self):
        x=self.row(); alias=gate_trade_rows([x],"BTC_USDT",.0001)
        x["create_time_ms"]=1797341974871
        self.assertEqual(alias,gate_trade_rows([x],"BTC_USDT",.0001))
    def test_disagreeing_fields_are_not_rescaled(self):
        x=self.row(); x["create_time_ms"]-=.5
        with self.assertRaises(ValueError):gate_trade_rows([x],"BTC_USDT",.0001)
    def test_stale_and_future_remain_rejected(self):
        rows=[(str(i),1797341974871+i,100,1) for i in range(10)]
        for now in [1797341970000,1797342200000]:
            with self.assertRaises(ValueError):checked_trades(rows,now)
if __name__=="__main__":unittest.main()

import io
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch, Mock

import pandas as pd
import requests
import streamlit as st
from streamlit.testing.v1 import AppTest
from utils.charts import chart
from utils.data_fetcher import fetch, cached
from utils.feed import STOCKS, synthetic, publish_snapshot, read_saved, stale, export_csv
from utils.data_processor import prepare, changes, window


def batch():
    return pd.concat([synthetic("AUR").tail(4).reset_index().assign(
        Symbol=s, Fetched="2026-01-01T10:00:00+05:00", Source="Fixture")
        for s in STOCKS], ignore_index=True)


class Studio(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "stock_data.csv"
        self.net = self.enterContext(patch("requests.Session.request", side_effect=requests.Timeout))
        self.enterContext(patch.dict(os.environ, EQUITY_PRIVATE="0", EQUITY_NETWORK="0"))
        self.enterContext(patch("utils.feed.SNAPSHOT", self.path))
        prior_address = st.get_option("server.address")
        st.config.set_option("server.address", "127.0.0.1")
        self.addCleanup(st.config.set_option, "server.address", prior_address)
        cached.clear()

    def app(self):
        return AppTest.from_file("app.py", default_timeout=60).run()

    def test_dates_charts(self):
        app = self.app()
        self.assertFalse(app.exception)
        app.toggle[0].set_value(True).run()
        self.assertTrue(app.info)
        app.date_input[0].set_value((date(2024,1,1), date(2024,1,5))).run()
        self.assertEqual(len(app.dataframe[0].value),5)
        self.assertIn("05 Jan 2024", app.subheader[0].value)
        for mode in ("Candles","Volume","Price"):
            next(r for r in app.radio if r.label=="Chart").set_value(mode).run()
            self.assertFalse(app.exception)
            self.assertTrue(app.get("plotly_chart"))
        app.date_input[0].set_value((date(2024,1,6),date(2024,1,7))).run()
        self.assertTrue(app.info)
        self.assertFalse(app.dataframe)
        self.net.assert_not_called()

    def test_exports(self):
        frame = synthetic("AUR").tail(5)
        data = pd.read_csv(io.BytesIO(export_csv(frame,"AUR","Synthetic demo")))
        self.assertEqual(data.Close.tolist(), frame.Close.tolist())
        self.assertEqual(data.Date.tolist(), frame.index.strftime("%Y-%m-%d").tolist())
        self.assertEqual(set(data.Origin), {"Synthetic demo"})

    def test_traces(self):
        frame = prepare(synthetic("TID")).tail(20)
        self.assertEqual(chart(frame,"Candles").data[0].type,"candlestick")
        self.assertEqual(chart(frame,"Volume").data[0].type,"bar")
        self.assertEqual(len(chart(frame[["Close","SMA 20","SMA 50"]],"Price").data),3)
        self.assertEqual(chart(frame.tail(1),"Price").data[0].mode,"markers")

    def test_refresh_and_fallback(self):
        publish_snapshot(batch(), self.path)
        os.environ.update(EQUITY_PRIVATE="1", EQUITY_NETWORK="1")
        app = self.app()
        self.assertFalse(app.exception)
        self.assertTrue(app.warning)
        self.assertEqual(self.net.call_count,1)
        app.button[0].click().run()
        self.assertEqual(self.net.call_count,2)
        for symbol in STOCKS:
            app.selectbox[0].select(symbol).run()
            self.assertFalse(app.exception)
            df, _ = read_saved(self.path,symbol)
            table = app.dataframe[0].value
            self.assertEqual(len(table),len(window(df,"6M")))
            self.assertEqual(table.Close.iloc[0],df.Close.iloc[-1])
            prev,d,pct = changes(df)
            self.assertEqual(d,table.Close.iloc[0]-table.Close.iloc[1])
            self.assertEqual(pct,d/prev*100)

    def test_bad_archive(self):
        os.environ["EQUITY_PRIVATE"]="1"
        self.path.write_text("not,a,snapshot")
        app = self.app()
        self.assertFalse(app.exception)
        self.assertTrue(app.error)
        self.net.assert_not_called()

    def test_bad_response(self):
        page = Mock(text="broken",url="fixture")
        page.json.return_value = {"data":[[123,"bad"]]}
        self.net.side_effect = [page,page,page]
        daily, _, _, _, notes = fetch("OGDC")
        self.assertTrue(daily.empty and notes)
        self.net.side_effect = requests.HTTPError(response=Mock(status_code=429))
        self.assertIn("429",fetch("OGDC")[-1][0])

    def test_stale(self):
        now = pd.Timestamp("2026-01-04",tz="Asia/Karachi")
        self.assertFalse(stale(pd.Timestamp("2026-01-01"),now,72))
        self.assertTrue(stale(pd.Timestamp("2025-12-31"),now,72))

    def test_replacement(self):
        raw = batch()
        publish_snapshot(raw,self.path)
        before = self.path.read_bytes()
        for bad in (raw.iloc[1:],raw.iloc[4:],raw.assign(Close=-1),raw.assign(High=0),
                    raw.assign(Fetched="bad"),pd.concat([raw,raw])):
            with self.assertRaises(ValueError):
                publish_snapshot(bad,self.path)
            self.assertEqual(self.path.read_bytes(),before)
        publish_snapshot(raw.assign(Volume=42),self.path)
        self.assertEqual(self.path.with_suffix(".backup.csv").read_bytes(),before)
        self.assertTrue((read_saved(self.path,"OGDC")[0].Volume==42).all())

        publish_snapshot(raw.assign(Volume=43), self.path)
        self.assertEqual(len(list(self.path.parent.glob("*.backup.csv"))),2)

    def test_intraday(self):
        os.environ.update(EQUITY_PRIVATE="1", EQUITY_NETWORK="1")
        daily = synthetic("AUR").tail(3)
        ticks = pd.DataFrame({"Close":[15.0,16.0]},index=pd.DatetimeIndex(["2025-12-31 10:00","2025-12-31 10:01"],name="Date"))
        result = daily, ticks, "fixture", pd.Timestamp("2025-12-31 11:00",tz="Asia/Karachi"), []
        with patch("utils.data_fetcher.cached",return_value=result):
            app = self.app()
            next(r for r in app.radio if r.label=="Chart period").set_value("1D").run()
            self.assertFalse(app.exception)
            self.assertIn("16.00",app.info[0].value)
            self.assertTrue(any("hour" in w.value for w in app.warning))
            self.assertEqual(app.dataframe[-1].value.Close.iloc[0],daily.Close.iloc[-1])

    def test_interrupted_write(self):
        publish_snapshot(batch(),self.path)
        before = self.path.read_bytes()
        with patch("utils.feed.os.replace",side_effect=OSError), self.assertRaises(OSError):
            publish_snapshot(batch(),self.path)
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(len(list(self.path.parent.iterdir())),2)


    def test_known_calculations(self):
        from utils.data_processor import range_stats
        df = pd.DataFrame({"Close":[100.,120.,90.,99.],"Volume":[10,20,30,40]})
        self.assertEqual(changes(df), (90,9,10))
        self.assertEqual(changes(df.head(1)), (None,None,None))
        self.assertIsNone(changes(pd.DataFrame({"Close":[0,12]}))[2])
        change, trough, volume = range_stats(df)
        self.assertAlmostEqual(change,-1)
        self.assertAlmostEqual(trough,-25)
        self.assertEqual(volume,25)
        self.assertEqual(range_stats(df.head(1)),(None,None,10))
        moving = prepare(pd.DataFrame({"Close":range(1,51)}))
        self.assertEqual(moving["SMA 20"].iloc[-1],40.5)
        self.assertEqual(moving["SMA 50"].iloc[-1],25.5)
        self.assertTrue(pd.isna(moving["SMA 20"].iloc[18]))

    def test_demo_isolation(self):
        with patch("utils.feed.read_saved",side_effect=AssertionError), patch("utils.data_fetcher.cached",side_effect=AssertionError):
            app = self.app()
            for symbol in ("TID","GLN","AUR"):
                app.selectbox[0].select(symbol).run()
                self.assertFalse(app.exception)
                self.assertEqual(app.dataframe[0].value.Close.iloc[0],synthetic(symbol).Close.iloc[-1])
            app.checkbox[0].uncheck().run()
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertTrue(app.get("plotly_chart"))
            self.net.assert_not_called()

    def test_empty_and_reload(self):
        os.environ["EQUITY_PRIVATE"]="1"
        self.path.write_text("")
        app = self.app()
        self.assertTrue(app.error)
        batch().to_csv(self.path,index=False)
        app.button[0].click().run()
        self.assertFalse(app.error)
        self.assertTrue(app.dataframe)
        self.path.write_text("Symbol,Date,Close,Fetched")
        app.button[0].click().run()
        self.assertTrue(app.error)
        self.assertFalse(app.dataframe)
        self.net.assert_not_called()

    def test_missing_fields(self):
        os.environ["EQUITY_PRIVATE"]="1"
        batch().drop(columns=["Volume","High"]).to_csv(self.path,index=False)
        app = self.app()
        for mode in ("Volume","Candles"):
            next(r for r in app.radio if r.label=="Chart").set_value(mode).run()
            self.assertFalse(app.exception)
            self.assertIn("Missing fields",app.info[-1].value)
            self.assertFalse(app.get("plotly_chart"))

    def test_bad_timestamps(self):
        for date_string in ("2020-04-01T10:00:00+05:00","2099-12-30T12:00:00+05:00","2026-01-01"):
            batch().assign(Fetched=date_string).to_csv(self.path,index=False)
            with self.assertRaises(ValueError):
                read_saved(self.path,"OGDC")

    def test_actual_download(self):
        from utils.feed import export_csv as encode
        with patch("utils.feed.export_csv", wraps=encode) as capture:
            app = self.app()
            app.toggle[0].set_value(True).run()
            app.date_input[0].set_value((date(2024,2,1),date(2024,2,8))).run()
            self.assertFalse(app.exception)
            csv = pd.read_csv(io.BytesIO(encode(*capture.call_args.args)))
            self.assertEqual(len(csv),6)
            self.assertEqual(csv.Date.tolist(),app.dataframe[0].value.Date.tolist())
            self.assertEqual(csv.Close.tolist(),app.dataframe[0].value.Close.tolist())
            self.assertEqual(set(csv.RetrievedPKT),{"Simulated"})
            self.assertTrue(app.get("download_button"))


    def test_private_requires_loopback(self):
        st.config.set_option("server.address", "0.0.0.0")
        os.environ.update(EQUITY_PRIVATE="1", EQUITY_NETWORK="1")
        app = self.app()
        self.assertFalse(app.exception)
        self.assertIn("loopback-bound", app.error[0].value)
        self.assertFalse(app.dataframe)
        self.net.assert_not_called()

    def test_public_network_flag_cannot_enable_market_calls(self):
        os.environ.update(EQUITY_PRIVATE="0", EQUITY_NETWORK="1")
        st.config.set_option("server.address", None)
        with patch("utils.feed.read_saved", side_effect=AssertionError), patch("utils.data_fetcher.cached", side_effect=AssertionError):
            app = self.app()
            self.assertFalse(app.exception)
            self.assertTrue(app.dataframe)
            self.net.assert_not_called()

    def test_selected_range_known_change_and_export(self):
        from utils.feed import export_csv as encode
        from utils.data_processor import range_stats
        # Public date bounds are fixed to 2023-2025; these fictional dates exercise
        # the same 10 -> 12 -> 9 fixture with two observations inside the selection.
        frame = pd.DataFrame({"Close": [10., 12., 9.]}, index=pd.DatetimeIndex(
            ["2025-12-23", "2025-12-29", "2025-12-30"], name="Date"))
        with patch("utils.feed.synthetic", return_value=frame), patch("utils.feed.export_csv", wraps=encode) as capture:
            app = self.app()
            app.toggle[0].set_value(True).run()
            app.date_input[0].set_value((date(2025,12,29), date(2025,12,30))).run()
            self.assertFalse(app.exception)
            self.assertTrue(any("Selected range change | -25.00%" in c.value for c in app.caption))
            export = pd.read_csv(io.BytesIO(encode(*capture.call_args.args)))
            self.assertEqual(export.Date.tolist(), ["2025-12-30", "2025-12-29"])
            self.assertEqual(export.Close.tolist(), [9.0, 12.0])
            self.assertEqual(export.Close.tolist(), app.dataframe[0].value.Close.tolist())
            self.assertEqual(set(export.Origin), {"Synthetic demo"})
            app.date_input[0].set_value((date(2025,12,24), date(2025,12,27))).run()
            self.assertTrue(app.info)
            self.assertFalse(app.dataframe)
            self.assertFalse(any("Selected range change" in c.value for c in app.caption))
            app.date_input[0].set_value((date(2025,12,29), date(2025,12,29))).run()
            self.assertFalse(app.exception)
            self.assertTrue(any("Selected range change | N/A" in c.value for c in app.caption))
        exact = frame.copy()
        exact.index = pd.DatetimeIndex(["2026-12-24", "2026-12-28", "2026-12-29"], name="Date")
        self.assertAlmostEqual(range_stats(exact.loc["2026-12-28":"2026-12-29"])[0], -25)
        self.assertAlmostEqual(range_stats(exact)[0], -10)
        self.net.assert_not_called()

    def test_failed_refresh_retains_chart_and_data_timestamp_across_midnight(self):
        from utils.feed import export_csv as encode
        os.environ.update(EQUITY_PRIVATE="1", EQUITY_NETWORK="1")
        daily = pd.DataFrame({"Close":[10.,12.,9.]}, index=pd.DatetimeIndex(
            ["2026-12-24","2026-12-28","2026-12-29"], name="Date"))
        prior = pd.Timestamp("2026-12-29 10:30:00Z").tz_convert("Asia/Karachi")
        failure = pd.Timestamp("2026-12-29 19:10:00Z").tz_convert("Asia/Karachi")
        successful = (daily, pd.DataFrame(), "Fixture", prior, [])
        unsuccessful = (pd.DataFrame(), pd.DataFrame(), "Fixture", failure, ["Mock failure"])
        with patch("utils.data_fetcher.cached", return_value=successful) as cache, patch("utils.feed.now_pkt", return_value=prior) as clock, patch("utils.feed.export_csv", wraps=encode) as capture:
            app = self.app()
            self.assertFalse(app.exception)
            before = app.dataframe[0].value.copy()
            plot_before = app.get("plotly_chart")[0].proto.spec
            clock.return_value = failure
            cache.return_value = unsuccessful
            app.button[0].click().run()
            self.assertFalse(app.exception)
            pd.testing.assert_frame_equal(before, app.dataframe[0].value)
            self.assertEqual(plot_before, app.get("plotly_chart")[0].proto.spec)
            self.assertTrue(any("30 Dec 2026 00:10:00 PKT | Failed" in c.value for c in app.caption))
            self.assertTrue(any("Retrieved 29 Dec 2026 15:30:00 PKT" in c.value for c in app.caption))
            self.assertTrue(any("Latest available daily session | 29 Dec 2026" in c.value for c in app.caption))
            export = pd.read_csv(io.BytesIO(encode(*capture.call_args.args)))
            self.assertEqual(set(export.RetrievedPKT), {"2026-12-29T15:30:00+05:00"})
            self.assertEqual(export.Close.tolist(), before.Close.tolist())
            self.assertTrue(set(export.Origin).pop().startswith("Previous successful"))
        self.net.assert_not_called()

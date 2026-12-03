# nexttrain-data

Timetable data for the **下一班 (NextTrain)** iOS app: Taipei Metro, New Taipei Metro, Taoyuan Airport MRT, Danhai LRT and Ankeng LRT.

| File | What it is |
|---|---|
| `timetables.json` | All lines, stations and departure times, plus the national holiday calendar, in the app's format |
| `version.json` | `version`, `hash` and size of `timetables.json`; the app checks this small file first |
| `build_timetables.py` | Downloads from TDX and converts (same script as the app repo's `tools/`) |

A GitHub Action runs every Monday at 02:00 Taiwan time and commits only when the timetable actually changed (the hash covers the content, not the date). Run it by hand from the Actions tab with **Run workflow**.

## Data source

Data from the Ministry of Transportation and Communications **TDX** (Transport Data eXchange), https://tdx.transportdata.tw, used under the [Open Government Data License, version 1.0](https://data.gov.tw/license).

資料來源：交通部 TDX 運輸資料流通服務，依「政府資料開放授權條款－第1版」使用。

National holidays and make-up workdays come from the government office calendar (行政院人事行政總處「政府行政機關辦公日曆表」), via [ruyut/TaiwanCalendar](https://github.com/ruyut/TaiwanCalendar).

Timetables can change for disasters, suspensions of work and school, major events and long holidays; always check the operator's notices.

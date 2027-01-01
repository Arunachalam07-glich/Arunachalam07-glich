import datetime as dt
import tempfile
import unittest
from pathlib import Path
import calendar_snake as s

def sample(now):
    first,end=s.bounds(now)
    ds=s.dates(first.date(),end.date())
    weeks={}
    for i,d in enumerate(ds):
        col,row=s.grid_position(d,first.date())
        level=i%5
        weeks.setdefault(col,[]).append({"date":d.isoformat(),"weekday":row,"contributionCount":level*3,"contributionLevel":s.LEVELS[level],"color":s.PALETTES["light"][level]})
    return {"weeks":[{"contributionDays":x} for x in weeks.values()],"totalContributions":sum((i%5)*3 for i in range(len(ds)))}

class Tests(unittest.TestCase):
    def test_rollover_ist(self):
        for now,year in [(dt.datetime(2027,12,31,18,29,59,tzinfo=dt.timezone.utc),2027),(dt.datetime(2027,12,31,18,30,tzinfo=dt.timezone.utc),2028)]:
            first,last,actual=s.validate(sample(now),now)
            self.assertEqual(first.year,year)
            self.assertTrue(all(d.year==year for d in actual))
            if year==2028: self.assertEqual(len(actual),1)
    def test_full_leap_and_regular_years(self):
        for year in [2027,2028,2029,2032]:
            now=dt.datetime(year,12,31,23,59,tzinfo=s.TZ)
            first,last,actual=s.validate(sample(now),now)
            self.assertEqual(len(actual),366 if s.calendar.isleap(year) else 365)
            for theme in ["light","dark"]:
                s.verify_svg(s.svg(first,last,actual,theme),first,last,actual,theme)
    def test_future_and_first_day(self):
        now=dt.datetime(2027,1,1,10,tzinfo=s.TZ)
        first,last,actual=s.validate(sample(now),now)
        self.assertEqual(len(actual),1)
        s.verify_svg(s.svg(first,last,actual,"dark"),first,last,actual,"dark")
    def test_missing_duplicate_weekday_level_total(self):
        now=dt.datetime(2027,1,10,10,tzinfo=s.TZ)
        for kind in ["missing","duplicate","weekday","level","total"]:
            source=sample(now); days=source["weeks"][0]["contributionDays"]
            if kind=="missing": days.pop()
            if kind=="duplicate": days.append(days[0])
            if kind=="weekday": days[0]["weekday"]=(days[0]["weekday"]+1)%7
            if kind=="level": days[0]["contributionLevel"]="FOURTH_QUARTILE"
            if kind=="total": source["totalContributions"]+=1
            with self.assertRaises(ValueError): s.validate(source,now)
    def test_gif(self):
        now=dt.datetime(2028,2,29,12,tzinfo=s.TZ)
        first,last,actual=s.validate(sample(now),now)
        with tempfile.TemporaryDirectory() as temp:
            s.gif(first,last,actual,Path(temp)/"ocean.gif")
            self.assertGreater((Path(temp)/"ocean.gif").stat().st_size,1000)
if __name__=="__main__": unittest.main()

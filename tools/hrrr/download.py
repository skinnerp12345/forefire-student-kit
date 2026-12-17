"""Download only the needed GRIB2 messages (byte ranges from the .idx) of HRRR
native-level analyses: HGT/UGRD/VGRD on hybrid levels 1-25, surface HGT,
10 m UGRD/VGRD. One file per hour in OUT_DIR."""
import re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
OUT=sys.argv[1]; HOURS=sys.argv[2:]
BASE="https://noaa-hrrr-bdp-pds.s3.amazonaws.com/hrrr.20260825/conus/hrrr.t{hh}z.wrfnatf00.grib2"
want=re.compile(r":(HGT|UGRD|VGRD):([1-9]|1[0-9]|2[0-5]) hybrid level:|:HGT:surface:|:(UGRD|VGRD):10 m above ground:")
def fetch(hh):
    url=BASE.format(hh=hh); lines=urllib.request.urlopen(url+".idx").read().decode().splitlines()
    offs=[int(l.split(":")[1]) for l in lines]
    ranges=[(offs[i], offs[i+1]-1 if i+1<len(offs) else "") for i,l in enumerate(lines) if want.search(l)]
    with open(f"{OUT}/hrrr_{hh}z_subset.grib2","wb") as f:
        for a,b in ranges:
            req=urllib.request.Request(url,headers={"Range":f"bytes={a}-{b}"}); f.write(urllib.request.urlopen(req).read())
    return hh,len(ranges)
with ThreadPoolExecutor(5) as ex:
    for hh,n in ex.map(fetch,HOURS): print(hh,"Z:",n,"messages",flush=True)

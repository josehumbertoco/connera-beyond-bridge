"""Tramas reales con el numero de serie anonimizado."""
H = ("POST {p} HTTP/1.0\r\nHOST: monitoreobeyond.connera.com:80\r\nUser-Agent: Http 0.1\r\n"
     "Cache-Control: no-cache\r\nContent-Type: application/x-www-form-urlencoded\r\n"
     "Accept: */*\r\nContent-Length: {n}\r\n\r\n")
ID = "PV_ACCOUNT=admin&PV_INFO=BEYOND5KM2/2,0000-00000000X,20261229,{t}&FW_VER=CN0000,MX010201R,MX0201&"


def make(path, body):
    return (H.format(p=path, n=len(body)) + body).encode() + b"\0"


def live(t="090000", now=23700, today=3455, total=420560,
         dc="2085,616,12843,2127,544,11570,0,0,0", v="2319,1002", hz=6001, temp=44,
         status="0,0,0,0,0,0,0,0,3"):
    return make("/post_pvi_2.php", ID.format(t=t) +
                f"NOW_INFO={now}&TODAY_INFO={today}&TOTAL_INFO={total},1446300&DC_INFO={dc}"
                f"&AC_INFO={v},{now},{hz},0,0,0,0,0,0,0,0,{temp},{status}")


LIVE_1 = live()
LIVE_2 = live("092000", 24660, 3858, 420560, "2072,644,13343,2127,567,12060,0,0,0", "2311,1048", 6003, 45)
INTERVAL = make("/post_pvi_1.php", ID.format(t="091238") + "AC_INFO=20261229090000,455858,0,0,0,0")

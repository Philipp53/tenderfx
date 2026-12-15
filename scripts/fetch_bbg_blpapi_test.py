"""fetch_bbg_blpapi_test.py - FALLBACK diagnostic using the official blpapi
package (no xbbg). Only needed if every case in `fetch_bbg_data.py --bdh-test`
still fails client-side.

Install (Bloomberg's own PyPI repo - the package is not on the public PyPI):
    python -m pip install blpapi --index-url https://blpapi.bloomberg.com/repository/releases/python/simple/

What it does: opens a session on the local terminal's API port (127.0.0.1:8194),
sends ONE HistoricalDataRequest for EURUSD Curncy PX_LAST (a few weeks), and
prints the first/last row.

If this works while xbbg failed, the problem is xbbg's engine - we extend
this file into the full pull. If this ALSO fails, the login's API data access
is genuinely blocked (needs the lab admin / WORKFLOW approval).
"""
import sys

try:
    import blpapi
except ImportError:
    raise SystemExit(
        "error: blpapi not installed - run:\n"
        "  python -m pip install blpapi --index-url "
        "https://blpapi.bloomberg.com/repository/releases/python/simple/\n")

HOST, PORT = "127.0.0.1", 8194
START, END = "2024-09-06", "2024-10-04"
SECURITY, FIELD = "EURUSD Curncy", "PX_LAST"


def main():
    opts = blpapi.SessionOptions()
    opts.setServerHost(HOST)
    opts.setServerPort(PORT)
    session = blpapi.Session(opts)
    if not session.start():
        raise SystemExit("error: cannot start session - is the terminal "
                         "logged in with API enabled?")
    if not session.openService("//blp/refdata"):
        session.stop()
        raise SystemExit("error: cannot open //blp/refdata service - API "
                         "entitlement issue on this login")

    svc = session.getService("//blp/refdata")
    req = svc.createRequest("HistoricalDataRequest")
    req.getElement("securities").appendValue(SECURITY)
    req.getElement("fields").appendValue(FIELD)
    req.setElement("startDate", START)
    req.setElement("endDate", END)
    req.setElement("periodicitySelection", "DAILY")
    cid = blpapi.CorrelationId("bdh-test")
    session.sendRequest(req, cid)

    rows = 0
    while True:
        ev = session.nextEvent(5000)
        if ev.eventType() in (blpapi.Event.RESPONSE, blpapi.Event.REQUEST_STATUS):
            for msg in ev:
                if msg.correlationId() != cid:
                    continue
                sec = msg.getElement("securityData")
                if sec.hasElement("securityError") and \
                        sec.getElement("securityError").numElements():
                    print("securityError:",
                          sec.getElement("securityError").getElementAsString(
                              "message"))
                flds = sec.getElement("fieldData")
                n = flds.numValues()
                print("rows:", n)
                if n:
                    print(flds.getValueAsElement(0))
                    print(flds.getValueAsElement(n - 1))
                    rows += n
            break
    session.stop()
    if rows:
        print("BLPAPI BDH TEST: OK")
        return 0
    print("BLPAPI BDH TEST: FAILED - no rows", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""A stand-in for Bloomberg's `blpapi`, implementing only the calls Talanton makes.

It follows the shapes of the Desktop API documentation (Session, Service,
Request, Event, Message, Element). It proves that Talanton's provider walks the
answers correctly; it does not prove that a real Terminal answers the same way.
"""

from datetime import datetime


class Element:
    def __init__(self, value):
        self.value = value

    def hasElement(self, name):
        return isinstance(self.value, dict) and name in self.value

    def getElement(self, name):
        if isinstance(name, int):
            return Element(list(self.value.values())[name])
        return Element(self.value[name])

    def isArray(self):
        return isinstance(self.value, list)

    def numValues(self):
        return len(self.value)

    def getValueAsElement(self, i):
        return Element(self.value[i])

    def getValue(self):
        return self.value

    def getElementAsDatetime(self, name):
        return self.value[name]

    def getElementAsFloat(self, name):
        return float(self.value[name])


class Message(Element):
    pass


class Event(list):
    RESPONSE, TIMEOUT, PARTIAL_RESPONSE = 5, 10, 6

    def __init__(self, kind, messages):
        super().__init__(messages)
        self.kind = kind

    def eventType(self):
        return self.kind


class Request:
    def __init__(self, kind):
        self.kind, self.lists, self.params = kind, {}, {}

    def append(self, name, value):
        self.lists.setdefault(name, []).append(value)

    def set(self, name, value):
        self.params[name] = value


class Service:
    def createRequest(self, kind):
        return Request(kind)


class SessionOptions:
    def setServerHost(self, host):
        self.host = host

    def setServerPort(self, port):
        self.port = port


TERMINAL = {   # what the fake Terminal knows: field values per security
    "MAT US Equity": {"PX_LAST": 18.42, "CRNCY": "USD", "EQY_RAW_BETA": 1.12, "EQY_BETA": 1.08,
                      "BLOOMBERG_PEERS": [{"Peer Ticker": "HAS US"}, {"Peer Ticker": "JAKK US"}, {"Peer Ticker": "7832 JP"}]},
}


class Session:
    def __init__(self, options):
        self.options, self.pending = options, []

    def start(self):
        return True

    def openService(self, name):
        return name == "//blp/refdata"

    def getService(self, name):
        return Service()

    def sendRequest(self, request):
        sec = request.lists["securities"][0]
        known = TERMINAL.get(sec, {})
        if request.kind == "ReferenceDataRequest":
            data = {f: known[f] for f in request.lists["fields"] if f in known}
            block = [{"security": sec, "fieldData": data}]
        else:
            rows = [{"date": datetime(2026, m, 28), "PX_LAST": 15 + m} for m in range(1, 12)]
            block = {"security": sec, "fieldData": rows}
        self.pending.append(Event(Event.RESPONSE, [Message({"securityData": block})]))

    def nextEvent(self, timeout):
        return self.pending.pop(0) if self.pending else Event(Event.TIMEOUT, [])

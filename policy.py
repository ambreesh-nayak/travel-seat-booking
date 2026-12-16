"""Synthetic workflow rules for Travel Seat Booking."""
SPEC = {
  "title": "Travel Seat Booking",
  "summary": "Reserve synthetic route seats without payment or passenger records.",
  "fields": [
    [
      "route",
      "Synthetic route label",
      "text"
    ],
    [
      "capacity",
      "Seat count",
      "number"
    ]
  ],
  "action": "Reserve or cancel seats",
  "change": [
    [
      "mode",
      "Action",
      "select",
      [
        "reserve",
        "cancel"
      ]
    ],
    [
      "seats",
      "Seats",
      "number"
    ],
    [
      "reference",
      "Synthetic booking reference",
      "text"
    ]
  ]
}
DEMO = {"route":"R-17 city shuttle","capacity":12}
STEP = {"mode":"reserve","seats":3,"reference":"DEMO-17"}
FAIL = {"mode":"reserve","seats":99,"reference":"DEMO-OVER"}

def initialize(data, records):
    if any(x["route"].casefold() == data["route"].casefold() for x in records):
        raise Policy("Route labels must be unique")
    return {**data, "bookings": {}}

def transition(data, record, records):
    seats, key = data["seats"], data["reference"]
    bookings = record["bookings"].copy()
    if data["mode"] == "reserve":
        if key in bookings or sum(bookings.values()) + seats > record["capacity"]:
            raise Policy("Duplicate booking reference or insufficient remaining seats")
        bookings[key] = seats
    else:
        if bookings.get(key) != seats:
            raise Policy("Cancel using the original reference and exact seat count")
        del bookings[key]
    return {**record, "bookings": bookings}

def decorate(record):
    return {**record, "seats_available": record["capacity"] - sum(record["bookings"].values())}

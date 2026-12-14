"""Show a scoped fence and an explicit offline recovery."""
import json
from decimal import Decimal
from nex_market_data import BookReconstructor, Market
from generate_demo import events

records = iter(events())
header = next(records)
market = header["markets"][0]
engine = BookReconstructor([Market(**{**market, "tick_size": Decimal(market["tick_size"])})])
for record in records:
    if record["type"] == "resync":
        engine.resynchronize(record["condition"])
        print("resync: waiting for two fresh books")
        continue
    wire = json.loads(record["wire"])
    if isinstance(wire, dict) and wire["event_type"] == "price_change":
        # Venue-style mirrors share seq but have opposite sides and complementary prices.
        mirrored = wire["price_changes"][1]
        mirrored.update(side="SELL", price="0.60")
    result = engine.apply(json.dumps(wire).encode(),
                          wall_ns=record["wall_ns"], mono_ns=record["mono_ns"])
    print(f"pairs={len(result.confirmed)} fences={result.fences}")

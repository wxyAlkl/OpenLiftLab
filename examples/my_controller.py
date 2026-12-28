"""Start here. The lab constructs a fresh instance on each reset or scored run."""


class Controller:
    def decide(self, frame):
        # Serve selected stops first. Reserve calls across cars using the public
        # observation so two idle cars do not claim the same floor and direction.
        orders = []
        taken = {(c["goal"], c["pickup"]) for c in frame["cars"] if c["goal"]}
        for car in frame["cars"]:
            if not car["available"] or car["phase"] != "idle":
                continue
            floor = car["floor"]
            if car["inside"]:
                target = min(car["inside"], key=lambda f: abs(f - floor))
                orders.append({"car": car["id"], "target": target})
                continue
            pending = [c for c in frame["calls"] if (c["floor"], c["direction"]) not in taken]
            if pending:
                # Change this score to test your own dispatch rule.
                best = min(pending, key=lambda h: abs(h["floor"] - floor) - 0.5 * h["age"])
                taken.add((best["floor"], best["direction"]))
                orders.append(
                    {"car": car["id"], "target": best["floor"], "direction": best["direction"]}
                )
        return orders

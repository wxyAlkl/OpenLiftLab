"""Single car example: separate travel, door command, and dwell phases."""


class Controller:
    def __init__(self):
        self.arriving = None

    def decide(self, frame):
        c = frame["cars"][0]
        if not c["available"] or c["phase"] != "idle":
            return []
        if self.arriving == c["floor"]:
            self.arriving = None
            return [{"car": 1, "action": "open"}]
        if c["inside"]:
            target = c["inside"][0]
        elif frame["calls"]:
            target = max(frame["calls"], key=lambda h: h["age"])["floor"]
        else:
            return []
        if target == c["floor"]:
            return [{"car": 1, "action": "open"}]
        self.arriving = target
        return [{"car": 1, "action": "park", "target": target}]

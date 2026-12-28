// C++17 + nlohmann/json (include directory supplied by the developer).
#include <iostream>
#include <set>
#include <utility>
#include <nlohmann/json.hpp>
using json = nlohmann::json;

int main() {
    std::string line;
    while (std::getline(std::cin, line)) {
        const json frame = json::parse(line);
        json result = json::array();
        std::set<std::pair<int,int>> reserved;
        for (const auto& c : frame.at("cars"))
            if (c.at("phase") == "run")
                reserved.emplace(c.at("goal").get<int>(), c.at("pickup").get<int>());
        for (const auto& c : frame.at("cars")) {
            if (!c.at("available").get<bool>() || c.at("phase") != "idle") continue;
            int id = c.at("id");
            if (!c.at("inside").empty()) {
                result.push_back({{"car", id}, {"target", c.at("inside").at(0)}});
                continue;
            }
            // Dispatch to the oldest uncovered hall request.
            double age = -1;
            int floor = 0, way = 0;
            for (const auto& hall : frame.at("calls")) {
                int f = hall.at("floor"), d = hall.at("direction");
                if (!reserved.count({f,d}) && hall.at("age").get<double>() > age) {
                    floor = f; way = d; age = hall.at("age");
                }
            }
            if (floor) {
                result.push_back({{"car",id},{"target",floor},{"direction",way}});
                reserved.emplace(floor,way);
            }
        }
        std::cout << result.dump() << std::endl;
    }
}

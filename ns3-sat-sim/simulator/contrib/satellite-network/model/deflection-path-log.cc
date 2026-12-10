#include "deflection-path-log.h"
#include <cstdlib>
#include <fstream>
#include <memory>
#include <string>
#include <unordered_map>

namespace ns3 {

namespace {

std::unordered_map<int32_t, std::unique_ptr<std::ofstream>>& OpenLogs() {
    static std::unordered_map<int32_t, std::unique_ptr<std::ofstream>> open_logs;
    return open_logs;
}

}

void DeflectionPathLog::Append(int32_t target_node_id, int64_t time_ns, double avg_num_deflections) {
    auto& open_logs = OpenLogs();
    auto it = open_logs.find(target_node_id);
    if (it == open_logs.end()) {
        const char* log_dir_env = std::getenv("DEFLECTION_LOG_DIR");
        std::string base_dir = log_dir_env ? std::string(log_dir_env) + "/" : "./";
        std::string filename = base_dir + "m_paths_" + std::to_string(target_node_id) + ".txt";
        it = open_logs.emplace(target_node_id, std::unique_ptr<std::ofstream>(new std::ofstream(filename, std::ios::app))).first;
    }
    std::ofstream& outfile = *it->second;
    if (outfile.is_open()) {
        outfile << time_ns << " " << avg_num_deflections << "\n";
    }
}

}

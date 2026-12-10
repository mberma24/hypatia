#ifndef DEFLECTION_PATH_LOG_H
#define DEFLECTION_PATH_LOG_H

#include <cstdint>

namespace ns3 {

/**
 * Appends "<time_ns> <average deflections>" lines to m_paths_<target_node_id>.txt in the
 * directory named by the DEFLECTION_LOG_DIR environment variable (or the current directory).
 *
 * The files are opened once and kept open (buffered) for the whole run, instead of being
 * opened and closed for every line. All arbiters share the same stream per target, so the
 * lines end up in the same order as before. The streams are flushed when the program exits.
 */
class DeflectionPathLog
{
public:
    static void Append(int32_t target_node_id, int64_t time_ns, double avg_num_deflections);
};

}

#endif // DEFLECTION_PATH_LOG_H

import math
import networkx as nx
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra


def calculate_fstate_shortest_path_without_gs_relaying(
        output_dynamic_state_dir,
        time_since_epoch_ns,
        num_satellites,
        num_ground_stations,
        sat_net_graph_only_satellites_with_isls,
        num_isls_per_sat,
        gid_to_sat_gsl_if_idx,
        ground_station_satellites_in_range_candidates,
        sat_neighbor_to_if,
        prev_fstate,
        enable_verbose_logs
):

    # Calculate shortest path distances
    if enable_verbose_logs:
        print("  > Calculating Floyd-Warshall for graph without ground-station relays")
    # (Note: Numpy has a deprecation warning here because of how networkx uses matrices)
    dist_sat_net_without_gs = nx.floyd_warshall_numpy(sat_net_graph_only_satellites_with_isls)

    # Forwarding state
    fstate = {}

    # Now write state to file for complete graph
    output_filename = output_dynamic_state_dir + "/fstate_" + str(time_since_epoch_ns) + ".txt"
    if enable_verbose_logs:
        print("  > Writing forwarding state to: " + output_filename)
    with open(output_filename, "w+") as f_out:

        # Satellites to ground stations
        # From the satellites attached to the destination ground station,
        # select the one which promises the shortest path to the destination ground station (getting there + last hop)
        dist_satellite_to_ground_station = {}
        for curr in range(num_satellites):
            for dst_gid in range(num_ground_stations):
                dst_gs_node_id = num_satellites + dst_gid

                # Among the satellites in range of the destination ground station,
                # find the one which promises the shortest distance
                possible_dst_sats = ground_station_satellites_in_range_candidates[dst_gid]
                possibilities = []
                for b in possible_dst_sats:
                    if not math.isinf(dist_sat_net_without_gs[(curr, b[1])]):  # Must be reachable
                        possibilities.append(
                            (
                                dist_sat_net_without_gs[(curr, b[1])] + b[0],
                                b[1]
                            )
                        )
                possibilities = list(sorted(possibilities))

                # By default, if there is no satellite in range for the
                # destination ground station, it will be dropped (indicated by -1)
                next_hop_decision = (-1, -1, -1)
                distance_to_ground_station_m = float("inf")
                if len(possibilities) > 0:
                    dst_sat = possibilities[0][1]
                    distance_to_ground_station_m = possibilities[0][0]

                    # If the current node is not that satellite, determine how to get to the satellite
                    if curr != dst_sat:

                        # Among its neighbors, find the one which promises the
                        # lowest distance to reach the destination satellite
                        best_distance_m = 1000000000000000
                        for neighbor_id in sat_net_graph_only_satellites_with_isls.neighbors(curr):
                            distance_m = (
                                    sat_net_graph_only_satellites_with_isls.edges[(curr, neighbor_id)]["weight"]
                                    +
                                    dist_sat_net_without_gs[(neighbor_id, dst_sat)]
                            )
                            if distance_m < best_distance_m:
                                next_hop_decision = (
                                    neighbor_id,
                                    sat_neighbor_to_if[(curr, neighbor_id)],
                                    sat_neighbor_to_if[(neighbor_id, curr)]
                                )
                                best_distance_m = distance_m

                    else:
                        # This is the destination satellite, as such the next hop is the ground station itself
                        next_hop_decision = (
                            dst_gs_node_id,
                            num_isls_per_sat[dst_sat] + gid_to_sat_gsl_if_idx[dst_gid],
                            0
                        )

                # In any case, save the distance of the satellite to the ground station to re-use
                # when we calculate ground station to ground station forwarding
                dist_satellite_to_ground_station[(curr, dst_gs_node_id)] = distance_to_ground_station_m

                # Write to forwarding state
                if not prev_fstate or prev_fstate[(curr, dst_gs_node_id)] != next_hop_decision:
                    f_out.write("%d,%d,%d,%d,%d\n" % (
                        curr,
                        dst_gs_node_id,
                        next_hop_decision[0],
                        next_hop_decision[1],
                        next_hop_decision[2]
                    ))
                fstate[(curr, dst_gs_node_id)] = next_hop_decision

        # Ground stations to ground stations
        # Choose the source satellite which promises the shortest path
        for src_gid in range(num_ground_stations):
            for dst_gid in range(num_ground_stations):
                if src_gid != dst_gid:
                    src_gs_node_id = num_satellites + src_gid
                    dst_gs_node_id = num_satellites + dst_gid

                    # Among the satellites in range of the source ground station,
                    # find the one which promises the shortest distance
                    possible_src_sats = ground_station_satellites_in_range_candidates[src_gid]
                    possibilities = []
                    for a in possible_src_sats:
                        best_distance_offered_m = dist_satellite_to_ground_station[(a[1], dst_gs_node_id)]
                        if not math.isinf(best_distance_offered_m):
                            possibilities.append(
                                (
                                    a[0] + best_distance_offered_m,
                                    a[1]
                                )
                            )
                    possibilities = sorted(possibilities)

                    # By default, if there is no satellite in range for one of the
                    # ground stations, it will be dropped (indicated by -1)
                    next_hop_decision = (-1, -1, -1)
                    if len(possibilities) > 0:
                        src_sat_id = possibilities[0][1]
                        next_hop_decision = (
                            src_sat_id,
                            0,
                            num_isls_per_sat[src_sat_id] + gid_to_sat_gsl_if_idx[src_gid]
                        )

                    # Update forwarding state
                    if not prev_fstate or prev_fstate[(src_gs_node_id, dst_gs_node_id)] != next_hop_decision:
                        f_out.write("%d,%d,%d,%d,%d\n" % (
                            src_gs_node_id,
                            dst_gs_node_id,
                            next_hop_decision[0],
                            next_hop_decision[1],
                            next_hop_decision[2]
                        ))
                    fstate[(src_gs_node_id, dst_gs_node_id)] = next_hop_decision

    # Finally return result
    return fstate


def calculate_fstate_shortest_path_with_gs_relaying(
        output_dynamic_state_dir,
        time_since_epoch_ns,
        num_satellites,
        num_ground_stations,
        sat_net_graph,
        num_isls_per_sat,
        gid_to_sat_gsl_if_idx,
        sat_neighbor_to_if,
        prev_fstate,
        enable_verbose_logs
):

    # Calculate shortest paths
    if enable_verbose_logs:
        print("  > Calculating Floyd-Warshall for graph including ground-station relays")
    # (Note: Numpy has a deprecation warning here because of how networkx uses matrices)
    dist_sat_net = nx.floyd_warshall_numpy(sat_net_graph)

    # Forwarding state
    fstate = {}

    # Now write state to file for complete graph
    output_filename = output_dynamic_state_dir + "/fstate_" + str(time_since_epoch_ns) + ".txt"
    if enable_verbose_logs:
        print("  > Writing forwarding state to: " + output_filename)
    with open(output_filename, "w+") as f_out:

        # Satellites and ground stations to ground stations
        for current_node_id in range(num_satellites + num_ground_stations):
            for dst_gid in range(num_ground_stations):
                dst_gs_node_id = num_satellites + dst_gid

                # Cannot forward to itself
                if current_node_id != dst_gs_node_id:

                    # Among its neighbors, find the one which promises the
                    # lowest distance to reach the destination satellite
                    next_hop_decision = (-1, -1, -1)
                    best_distance_m = 1000000000000000
                    for neighbor_id in sat_net_graph.neighbors(current_node_id):

                        # Any neighbor must be reachable
                        if math.isinf(dist_sat_net[(current_node_id, neighbor_id)]):
                            raise ValueError("Neighbor cannot be unreachable")

                        # Calculate distance = next-hop + distance the next hop node promises
                        distance_m = (
                            sat_net_graph.edges[(current_node_id, neighbor_id)]["weight"]
                            +
                            dist_sat_net[(neighbor_id, dst_gs_node_id)]
                        )
                        if (
                                not math.isinf(dist_sat_net[(neighbor_id, dst_gs_node_id)])
                                and
                                distance_m < best_distance_m
                        ):

                            # Check node identifiers to determine what are the
                            # correct interface identifiers
                            if current_node_id >= num_satellites and neighbor_id < num_satellites:  # GS to sat.
                                my_if = 0
                                next_hop_if = (
                                    num_isls_per_sat[neighbor_id]
                                    +
                                    gid_to_sat_gsl_if_idx[current_node_id - num_satellites]
                                )

                            elif current_node_id < num_satellites and neighbor_id >= num_satellites:  # Sat. to GS
                                my_if = (
                                    num_isls_per_sat[current_node_id]
                                    +
                                    gid_to_sat_gsl_if_idx[neighbor_id - num_satellites]
                                )
                                next_hop_if = 0

                            elif current_node_id < num_satellites and neighbor_id < num_satellites:  # Sat. to sat.
                                my_if = sat_neighbor_to_if[(current_node_id, neighbor_id)]
                                next_hop_if = sat_neighbor_to_if[(neighbor_id, current_node_id)]

                            else:  # GS to GS
                                raise ValueError("GS-to-GS link cannot exist")

                            # Write the next-hop decision
                            next_hop_decision = (
                                neighbor_id,  # Next-hop node identifier
                                my_if,        # My outgoing interface id
                                next_hop_if   # Next-hop incoming interface id
                            )

                            # Update best distance found
                            best_distance_m = distance_m

                    # Write to forwarding state
                    if not prev_fstate or prev_fstate[(current_node_id, dst_gs_node_id)] != next_hop_decision:
                        f_out.write("%d,%d,%d,%d,%d\n" % (
                            current_node_id,
                            dst_gs_node_id,
                            next_hop_decision[0],
                            next_hop_decision[1],
                            next_hop_decision[2]
                        ))
                    fstate[(current_node_id, dst_gs_node_id)] = next_hop_decision

    # Finally return result
    return fstate


def calculate_fstate_shortest_path_without_gs_relaying_downlink_uplink(
        output_dynamic_state_dir,
        time_since_epoch_ns,
        num_satellites,
        num_ground_stations,
        sat_net_graph_only_satellites_with_isls,
        num_isls_per_sat,
        gid_to_sat_gsl_if_idx,
        ground_station_satellites_in_range_candidates,
        sat_neighbor_to_if,
        prev_fstate,
        enable_verbose_logs
):

    # Calculate shortest path distances
    if enable_verbose_logs:
        print("  > Calculating Floyd-Warshall for graph without ground-station relays")
    # (Note: Numpy has a deprecation warning here because of how networkx uses matrices)
    dist_sat_net_without_gs = nx.floyd_warshall_numpy(sat_net_graph_only_satellites_with_isls)

    # Forwarding state
    fstate = {}

    # Now write state to file for complete graph
    output_filename = output_dynamic_state_dir + "/fstate_" + str(time_since_epoch_ns) + ".txt"
    if enable_verbose_logs:
        print("  > Writing forwarding state to: " + output_filename)
    with open(output_filename, "w+") as f_out:

        # Satellites to ground stations
        # From the satellites attached to the destination ground station,
        # select the one which promises the shortest path to the destination ground station (getting there + last hop)
        dist_satellite_to_ground_station = {}
        for curr in range(num_satellites):
            for dst_gid in range(num_ground_stations):
                dst_gs_node_id = num_satellites + dst_gid

                # Among the satellites in range of the destination ground station,
                # find the one which promises the shortest distance
                possible_dst_sats = ground_station_satellites_in_range_candidates[dst_gid]
                possibilities = []
                for b in possible_dst_sats:
                    if not math.isinf(dist_sat_net_without_gs[(curr, b[1])]):  # Must be reachable
                        possibilities.append(
                            (
                                dist_sat_net_without_gs[(curr, b[1])] + b[0],
                                b[1]
                            )
                        )
                possibilities = list(sorted(possibilities))

                # By default, if there is no satellite in range for the
                # destination ground station, it will be dropped (indicated by -1)
                next_hop_decision = (-1, -1, -1)
                distance_to_ground_station_m = float("inf")
                if len(possibilities) > 0:
                    dst_sat = possibilities[0][1]
                    distance_to_ground_station_m = possibilities[0][0]

                    # If the current node is not that satellite, determine how to get to the satellite
                    if curr != dst_sat:

                        # Among its neighbors, find the one which promises the
                        # lowest distance to reach the destination satellite
                        best_distance_m = 1000000000000000
                        for neighbor_id in sat_net_graph_only_satellites_with_isls.neighbors(curr):
                            distance_m = (
                                    sat_net_graph_only_satellites_with_isls.edges[(curr, neighbor_id)]["weight"]
                                    +
                                    dist_sat_net_without_gs[(neighbor_id, dst_sat)]
                            )
                            if distance_m < best_distance_m:
                                next_hop_decision = (
                                    neighbor_id,
                                    sat_neighbor_to_if[(curr, neighbor_id)],
                                    sat_neighbor_to_if[(neighbor_id, curr)]
                                )
                                best_distance_m = distance_m

                    else:
                        # This is the destination satellite, as such the next hop is the ground station itself
                        next_hop_decision = (
                            dst_gs_node_id,
                            num_isls_per_sat[dst_sat] + 1,
                            1
                        )

                # In any case, save the distance of the satellite to the ground station to re-use
                # when we calculate ground station to ground station forwarding
                dist_satellite_to_ground_station[(curr, dst_gs_node_id)] = distance_to_ground_station_m

                # Write to forwarding state
                if not prev_fstate or prev_fstate[(curr, dst_gs_node_id)] != next_hop_decision:
                    f_out.write("%d,%d,%d,%d,%d\n" % (
                        curr,
                        dst_gs_node_id,
                        next_hop_decision[0],
                        next_hop_decision[1],
                        next_hop_decision[2]
                    ))
                fstate[(curr, dst_gs_node_id)] = next_hop_decision

        # Ground stations to ground stations
        # Choose the source satellite which promises the shortest path
        for src_gid in range(num_ground_stations):
            for dst_gid in range(num_ground_stations):
                if src_gid != dst_gid:
                    src_gs_node_id = num_satellites + src_gid
                    dst_gs_node_id = num_satellites + dst_gid

                    # Among the satellites in range of the source ground station,
                    # find the one which promises the shortest distance
                    possible_src_sats = ground_station_satellites_in_range_candidates[src_gid]
                    possibilities = []
                    for a in possible_src_sats:
                        best_distance_offered_m = dist_satellite_to_ground_station[(a[1], dst_gs_node_id)]
                        if not math.isinf(best_distance_offered_m):
                            possibilities.append(
                                (
                                    a[0] + best_distance_offered_m,
                                    a[1]
                                )
                            )
                    possibilities = sorted(possibilities)

                    # By default, if there is no satellite in range for one of the
                    # ground stations, it will be dropped (indicated by -1)
                    next_hop_decision = (-1, -1, -1)
                    if len(possibilities) > 0:
                        src_sat_id = possibilities[0][1]
                        next_hop_decision = (
                            src_sat_id,
                            0,
                            num_isls_per_sat[src_sat_id] + 0
                        )

                    # Update forwarding state
                    if not prev_fstate or prev_fstate[(src_gs_node_id, dst_gs_node_id)] != next_hop_decision:
                        f_out.write("%d,%d,%d,%d,%d\n" % (
                            src_gs_node_id,
                            dst_gs_node_id,
                            next_hop_decision[0],
                            next_hop_decision[1],
                            next_hop_decision[2]
                        ))
                    fstate[(src_gs_node_id, dst_gs_node_id)] = next_hop_decision

    # Finally return result
    return fstate


def _shortest_path_distances_to_targets(sat_net_graph_only_satellites_with_isls, num_satellites, target_sids):
    """
    Shortest path distances from every satellite to each target satellite over the ISL graph.

    Replaces an all-pairs Floyd-Warshall (O(N^3)) with Dijkstra from only the targets
    (the satellites in range of some ground station). The graph is undirected, so the
    distance from a target to a satellite is the distance from that satellite to the target.

    :return: Matrix of shape (num_satellites, len(target_sids)); column k holds the distances to target_sids[k]
    """
    rows = []
    cols = []
    weights = []
    for (a, b, w) in sat_net_graph_only_satellites_with_isls.edges(data="weight"):
        rows.append(a)
        cols.append(b)
        weights.append(w)
    graph = csr_matrix((weights, (rows, cols)), shape=(num_satellites, num_satellites))
    if len(target_sids) == 0:
        return np.empty((num_satellites, 0))
    return dijkstra(graph, directed=False, indices=target_sids).T


def calculate_fstate_shortest_path_without_gs_relaying_downlink_uplink_lasthop_splitting(
        output_dynamic_state_dir,
        time_since_epoch_ns,
        num_satellites,
        num_ground_stations,
        sat_net_graph_only_satellites_with_isls,
        num_isls_per_sat,
        gid_to_sat_gsl_if_idx,
        ground_station_satellites_in_range_candidates,
        sat_neighbor_to_if,
        prev_fstate,
        enable_verbose_logs
):
    """
    Forwarding state where the satellite attached to the destination ground station may also
    hand the packet to a neighboring satellite that is in range of that ground station
    (the extra next hops are appended after the default one).

    This is a vectorized (numpy) version of the original loop-based implementation. It makes the
    same decisions with the same tie-breaking:
      - destination satellite: lowest (distance, satellite id), like sorting the possibilities
      - next hop: the first neighbor (in graph adjacency order) with the strictly lowest distance
      - source satellite of a ground station: lowest (distance, satellite id)
    """

    # Satellites in range of at least one ground station are the only possible destination satellites
    target_sids = sorted(set(
        sid for candidates in ground_station_satellites_in_range_candidates for (_, sid) in candidates
    ))
    target_col = {sid: k for k, sid in enumerate(target_sids)}

    if enable_verbose_logs:
        print("  > Calculating shortest paths (Dijkstra) to the %d satellites in range of a ground station"
              % len(target_sids))
    dist_to_target = _shortest_path_distances_to_targets(
        sat_net_graph_only_satellites_with_isls, num_satellites, target_sids
    )

    # Neighbors and ISL lengths per satellite, in graph adjacency order (which decides ties).
    # Padded with infinite length so satellites with fewer ISLs never pick a padding entry.
    neighbor_lists = [list(sat_net_graph_only_satellites_with_isls.adj[sid].items()) for sid in range(num_satellites)]
    max_degree = max([len(n) for n in neighbor_lists] + [1])
    neighbor_ids = np.zeros((num_satellites, max_degree), dtype=np.int64)
    neighbor_isl_m = np.full((num_satellites, max_degree), np.inf)
    for sid, neighbors in enumerate(neighbor_lists):
        for k, (neighbor_id, attributes) in enumerate(neighbors):
            neighbor_ids[sid, k] = neighbor_id
            neighbor_isl_m[sid, k] = attributes["weight"]
    neighbor_sets = [set(n for (n, _) in neighbors) for neighbors in neighbor_lists]

    all_sats = np.arange(num_satellites)

    # Satellites to ground stations
    # next_hop_decisions[dst_gid][curr] is the next hop tuple of satellite curr towards ground station dst_gid
    next_hop_decisions = []
    dist_satellite_to_ground_station = np.full((num_satellites, num_ground_stations), np.inf)
    for dst_gid in range(num_ground_stations):
        dst_gs_node_id = num_satellites + dst_gid
        possible_dst_sats = ground_station_satellites_in_range_candidates[dst_gid]

        # By default, if there is no satellite in range for the
        # destination ground station, it will be dropped (indicated by -1)
        decisions = [(-1, -1, -1)] * num_satellites
        if len(possible_dst_sats) > 0:
            candidate_sids = np.array([sid for (_, sid) in possible_dst_sats], dtype=np.int64)
            candidate_gsl_m = np.array([d for (d, _) in possible_dst_sats])
            candidate_cols = np.array([target_col[sid] for sid in candidate_sids], dtype=np.int64)

            # Distance via each candidate destination satellite (getting there + last hop)
            via_candidate_m = dist_to_target[:, candidate_cols] + candidate_gsl_m[np.newaxis, :]
            best_candidate = np.argmin(via_candidate_m, axis=1)  # First minimum = lowest satellite id on ties
            best_distance_m = via_candidate_m[all_sats, best_candidate]
            reachable = np.isfinite(best_distance_m)
            dst_sat = candidate_sids[best_candidate]
            dist_satellite_to_ground_station[:, dst_gid] = np.where(reachable, best_distance_m, np.inf)

            # Among its neighbors, find the one which promises the
            # lowest distance to reach the destination satellite
            dst_cols = candidate_cols[best_candidate]
            via_neighbor_m = neighbor_isl_m + dist_to_target[neighbor_ids, dst_cols[:, np.newaxis]]
            best_neighbor = np.argmin(via_neighbor_m, axis=1)  # First minimum = first neighbor on ties
            best_neighbor_m = via_neighbor_m[all_sats, best_neighbor]
            best_neighbor_id = neighbor_ids[all_sats, best_neighbor]

            reachable_list = reachable.tolist()
            dst_sat_list = dst_sat.tolist()
            best_neighbor_ok = (best_neighbor_m < 1000000000000000).tolist()
            best_neighbor_id_list = best_neighbor_id.tolist()
            for curr in range(num_satellites):
                if not reachable_list[curr]:
                    continue
                if curr != dst_sat_list[curr]:
                    if best_neighbor_ok[curr]:
                        neighbor_id = best_neighbor_id_list[curr]
                        decisions[curr] = (
                            neighbor_id,
                            sat_neighbor_to_if[(curr, neighbor_id)],
                            sat_neighbor_to_if[(neighbor_id, curr)]
                        )
                else:
                    # This is the destination satellite, as such the next hop is the ground station itself,
                    # or a nearby satellite that also reaches the ground station
                    decision = (
                        dst_gs_node_id,
                        num_isls_per_sat[curr] + 1,
                        1
                    )
                    for (_, candidate_sid) in possible_dst_sats:
                        if candidate_sid in neighbor_sets[curr]:
                            decision = decision + (
                                candidate_sid,
                                sat_neighbor_to_if[(curr, candidate_sid)],
                                sat_neighbor_to_if[(candidate_sid, curr)]
                            )
                    decisions[curr] = decision
        next_hop_decisions.append(decisions)

    # Ground stations to ground stations
    # Choose the source satellite which promises the shortest path
    gs_to_gs_decisions = []
    for src_gid in range(num_ground_stations):
        possible_src_sats = ground_station_satellites_in_range_candidates[src_gid]
        decisions = [(-1, -1, -1)] * num_ground_stations
        if len(possible_src_sats) > 0:
            candidate_sids = np.array([sid for (_, sid) in possible_src_sats], dtype=np.int64)
            candidate_gsl_m = np.array([d for (d, _) in possible_src_sats])
            via_candidate_m = candidate_gsl_m[:, np.newaxis] + dist_satellite_to_ground_station[candidate_sids, :]
            best_candidate = np.argmin(via_candidate_m, axis=0)  # First minimum = lowest satellite id on ties
            reachable = np.isfinite(via_candidate_m[best_candidate, np.arange(num_ground_stations)]).tolist()
            src_sat_list = candidate_sids[best_candidate].tolist()
            for dst_gid in range(num_ground_stations):
                if reachable[dst_gid]:
                    src_sat_id = src_sat_list[dst_gid]
                    decisions[dst_gid] = (src_sat_id, 0, num_isls_per_sat[src_sat_id] + 0)
        gs_to_gs_decisions.append(decisions)

    # Now write state to file for complete graph (only what changed since the previous time step)
    output_filename = output_dynamic_state_dir + "/fstate_" + str(time_since_epoch_ns) + ".txt"
    if enable_verbose_logs:
        print("  > Writing forwarding state to: " + output_filename)
    fstate = {}
    out_lines = []
    for curr in range(num_satellites):
        for dst_gid in range(num_ground_stations):
            dst_gs_node_id = num_satellites + dst_gid
            next_hop_decision = next_hop_decisions[dst_gid][curr]
            if not prev_fstate or prev_fstate[(curr, dst_gs_node_id)] != next_hop_decision:
                out_lines.append(",".join([str(curr), str(dst_gs_node_id)] + [str(x) for x in next_hop_decision]))
            fstate[(curr, dst_gs_node_id)] = next_hop_decision
    for src_gid in range(num_ground_stations):
        for dst_gid in range(num_ground_stations):
            if src_gid != dst_gid:
                src_gs_node_id = num_satellites + src_gid
                dst_gs_node_id = num_satellites + dst_gid
                next_hop_decision = gs_to_gs_decisions[src_gid][dst_gid]
                if not prev_fstate or prev_fstate[(src_gs_node_id, dst_gs_node_id)] != next_hop_decision:
                    out_lines.append("%d,%d,%d,%d,%d" % (
                        src_gs_node_id,
                        dst_gs_node_id,
                        next_hop_decision[0],
                        next_hop_decision[1],
                        next_hop_decision[2]
                    ))
                fstate[(src_gs_node_id, dst_gs_node_id)] = next_hop_decision
    with open(output_filename, "w+") as f_out:
        if out_lines:
            f_out.write("\n".join(out_lines) + "\n")

    # Finally return result
    return fstate

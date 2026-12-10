# The MIT License (MIT)
#
# Copyright (c) 2020 ETH Zurich
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

from satgen.distance_tools import *
from astropy import units as u
import math
import networkx as nx
import numpy as np
import ephem
import tempfile
from .algorithm_free_one_only_gs_relays import algorithm_free_one_only_gs_relays
from .algorithm_free_one_only_over_isls import algorithm_free_one_only_over_isls
from .algorithm_paired_many_only_over_isls import algorithm_paired_many_only_over_isls
from .algorithm_free_gs_one_sat_many_only_over_isls import algorithm_free_gs_one_sat_many_only_over_isls
from .algorithm_free_gs_one_sat_uplink_downlink_only_over_isls import algorithm_free_gs_one_sat_uplink_downlink_only_over_isls
from .algorithm_free_gs_one_sat_uplink_downlink_only_over_isls_lasthop_splitting import algorithm_free_gs_one_sat_uplink_downlink_only_over_isls_lasthop_splitting

# Satellites whose approximate distance to a ground station exceeds the max. GSL length by more
# than this are skipped without an exact ephem computation. The approximation (geodetic sub-satellite
# point vs. ephem's topocentric range) was measured to be off by at most ~19.4 km for Kuiper-630.
GSL_PREFILTER_MARGIN_M = 200000.0


def generate_dynamic_state(
        output_dynamic_state_dir,
        epoch,
        simulation_end_time_ns,
        time_step_ns,
        offset_ns,
        satellites,
        ground_stations,
        list_isls,
        list_gsl_interfaces_info,
        max_gsl_length_m,
        max_isl_length_m,
        dynamic_state_algorithm,  # Options:
                                  # "algorithm_free_one_only_gs_relays"
                                  # "algorithm_free_one_only_over_isls"
                                  # "algorithm_paired_many_only_over_isls"
        enable_verbose_logs
):
    if offset_ns % time_step_ns != 0:
        raise ValueError("Offset must be a multiple of time_step_ns")
    prev_output = None

    # The output files only contain what changed since the previous time step. When starting in
    # the middle (one of several parallel workers), first compute the state of the previous time
    # step (written to a throwaway directory), so the output is the same as one sequential run.
    if offset_ns >= time_step_ns:
        with tempfile.TemporaryDirectory() as seed_dir:
            prev_output = generate_dynamic_state_at(
                seed_dir,
                epoch,
                offset_ns - time_step_ns,
                satellites,
                ground_stations,
                list_isls,
                list_gsl_interfaces_info,
                max_gsl_length_m,
                max_isl_length_m,
                dynamic_state_algorithm,
                None,
                False
            )

    i = 0
    total_iterations = ((simulation_end_time_ns - offset_ns) / time_step_ns)
    progress_every = max(1, int(math.floor(total_iterations) / 10.0))
    for time_since_epoch_ns in range(offset_ns, simulation_end_time_ns, time_step_ns):
        if not enable_verbose_logs:
            if i % progress_every == 0:
                print("Progress: calculating for T=%d (time step granularity is still %d ms)" % (
                    time_since_epoch_ns, time_step_ns / 1000000
                ))
            i += 1
        prev_output = generate_dynamic_state_at(
            output_dynamic_state_dir,
            epoch,
            time_since_epoch_ns,
            satellites,
            ground_stations,
            list_isls,
            list_gsl_interfaces_info,
            max_gsl_length_m,
            max_isl_length_m,
            dynamic_state_algorithm,
            prev_output,
            enable_verbose_logs
        )


def generate_dynamic_state_at(
        output_dynamic_state_dir,
        epoch,
        time_since_epoch_ns,
        satellites,
        ground_stations,
        list_isls,
        list_gsl_interfaces_info,
        max_gsl_length_m,
        max_isl_length_m,
        dynamic_state_algorithm,
        prev_output,
        enable_verbose_logs
):
    if enable_verbose_logs:
        print("FORWARDING STATE AT T = " + (str(time_since_epoch_ns))
              + "ns (= " + str(time_since_epoch_ns / 1e9) + " seconds)")

    #################################

    if enable_verbose_logs:
        print("\nBASIC INFORMATION")

    # Time
    time = epoch + time_since_epoch_ns * u.ns
    if enable_verbose_logs:
        print("  > Epoch.................. " + str(epoch))
        print("  > Time since epoch....... " + str(time_since_epoch_ns) + " ns")
        print("  > Absolute time.......... " + str(time))

    # Graphs
    sat_net_graph_only_satellites_with_isls = nx.Graph()
    sat_net_graph_all_with_only_gsls = nx.Graph()

    # Information
    for i in range(len(satellites)):
        sat_net_graph_only_satellites_with_isls.add_node(i)
        sat_net_graph_all_with_only_gsls.add_node(i)
    for i in range(len(satellites) + len(ground_stations)):
        sat_net_graph_all_with_only_gsls.add_node(i)
    if enable_verbose_logs:
        print("  > Satellites............. " + str(len(satellites)))
        print("  > Ground stations........ " + str(len(ground_stations)))
        print("  > Max. range GSL......... " + str(max_gsl_length_m) + "m")
        print("  > Max. range ISL......... " + str(max_isl_length_m) + "m")

    #################################

    if enable_verbose_logs:
        print("\nISL INFORMATION")

    # Converting astropy times to strings is expensive, so do it once per time step
    # (the distance functions used to receive str(epoch), str(time) on every call)
    epoch_str = str(epoch)
    time_str = str(time)

    # Compute every satellite once from a reference observer at (0, 0, 0). This gives each
    # satellite's range to that observer (used for the ISL lengths, exactly as
    # distance_m_between_satellites computes them) and its geodetic position (used to
    # pre-filter which satellites can be in range of a ground station).
    reference_observer = ephem.Observer()
    reference_observer.epoch = epoch_str
    reference_observer.date = time_str
    reference_observer.lat = 0
    reference_observer.lon = 0
    reference_observer.elevation = 0
    satellite_ranges_m = [0.0] * len(satellites)
    satellite_cartesian = np.empty((len(satellites), 3))
    for sid in range(len(satellites)):
        satellites[sid].compute(reference_observer)
        satellite_ranges_m[sid] = satellites[sid].range
        satellite_cartesian[sid] = geodetic2cartesian(
            math.degrees(satellites[sid].sublat),
            math.degrees(satellites[sid].sublong),
            satellites[sid].elevation
        )

    # ISL edges
    total_num_isls = 0
    num_isls_per_sat = [0] * len(satellites)
    sat_neighbor_to_if = {}
    for (a, b) in list_isls:

        # ISLs are not permitted to exceed their maximum distance
        # TODO: Technically, they can (could just be ignored by forwarding state calculation),
        # TODO: but practically, defining a permanent ISL between two satellites which
        # TODO: can go out of distance is generally unwanted
        # (Same formula as distance_m_between_satellites, with both satellites already computed
        # for the same observer and time, so the result is identical)
        angle_radians = float(repr(ephem.separation(satellites[a], satellites[b])))
        range_a = satellite_ranges_m[a]
        range_b = satellite_ranges_m[b]
        sat_distance_m = math.sqrt(range_a ** 2 + range_b ** 2 - (2 * range_a * range_b * math.cos(angle_radians)))
        if sat_distance_m > max_isl_length_m:
            raise ValueError(
                "The distance between two satellites (%d and %d) "
                "with an ISL exceeded the maximum ISL length (%.2fm > %.2fm at t=%dns)"
                % (a, b, sat_distance_m, max_isl_length_m, time_since_epoch_ns)
            )

        # Add to networkx graph
        sat_net_graph_only_satellites_with_isls.add_edge(
            a, b, weight=sat_distance_m
        )

        # Interface mapping of ISLs
        sat_neighbor_to_if[(a, b)] = num_isls_per_sat[a]
        sat_neighbor_to_if[(b, a)] = num_isls_per_sat[b]
        num_isls_per_sat[a] += 1
        num_isls_per_sat[b] += 1
        total_num_isls += 1

    if enable_verbose_logs:
        print("  > Total ISLs............. " + str(len(list_isls)))
        print("  > Min. ISLs/satellite.... " + str(np.min(num_isls_per_sat)))
        print("  > Max. ISLs/satellite.... " + str(np.max(num_isls_per_sat)))

    #################################

    if enable_verbose_logs:
        print("\nGSL INTERFACE INFORMATION")

    satellite_gsl_if_count_list = list(map(
        lambda x: x["number_of_interfaces"],
        list_gsl_interfaces_info[0:len(satellites)]
    ))
    ground_station_gsl_if_count_list = list(map(
        lambda x: x["number_of_interfaces"],
        list_gsl_interfaces_info[len(satellites):(len(satellites) + len(ground_stations))]
    ))
    if enable_verbose_logs:
        print("  > Min. GSL IFs/satellite........ " + str(np.min(satellite_gsl_if_count_list)))
        print("  > Max. GSL IFs/satellite........ " + str(np.max(satellite_gsl_if_count_list)))
        print("  > Min. GSL IFs/ground station... " + str(np.min(ground_station_gsl_if_count_list)))
        print("  > Max. GSL IFs/ground_station... " + str(np.max(ground_station_gsl_if_count_list)))

    #################################

    if enable_verbose_logs:
        print("\nGSL IN-RANGE INFORMATION")

    # What satellites can a ground station see
    #
    # The exact distance comes from ephem (as in distance_m_ground_station_to_satellite), which is
    # expensive. A cheap geometric distance (within ~20 km of ephem's value) first rules out
    # satellites that are clearly too far away; only the rest get the exact ephem computation.
    # The margin is 10x the measured approximation error, so no in-range satellite is skipped.
    ground_station_satellites_in_range = []
    for ground_station in ground_stations:
        ground_station_cartesian = np.array([
            ground_station["cartesian_x"], ground_station["cartesian_y"], ground_station["cartesian_z"]
        ])
        approx_distance_m = np.sqrt(np.sum((satellite_cartesian - ground_station_cartesian) ** 2, axis=1))
        candidate_sids = np.nonzero(approx_distance_m <= max_gsl_length_m + GSL_PREFILTER_MARGIN_M)[0]

        # Same observer as distance_m_ground_station_to_satellite, created once per ground station
        observer = ephem.Observer()
        observer.epoch = epoch_str
        observer.date = time_str
        observer.lat = str(ground_station["latitude_degrees_str"])   # String argument is in degrees
        observer.lon = str(ground_station["longitude_degrees_str"])  # (a float would be radians)
        observer.elevation = ground_station["elevation_m_float"]

        # Find satellites in range
        satellites_in_range = []
        for sid in candidate_sids.tolist():
            satellites[sid].compute(observer)
            distance_m = satellites[sid].range
            if distance_m <= max_gsl_length_m:
                satellites_in_range.append((distance_m, sid))
                sat_net_graph_all_with_only_gsls.add_edge(
                    sid, len(satellites) + ground_station["gid"], weight=distance_m
                )

        ground_station_satellites_in_range.append(satellites_in_range)

    # Print how many are in range
    ground_station_num_in_range = list(map(lambda x: len(x), ground_station_satellites_in_range))
    if enable_verbose_logs:
        print("  > Min. satellites in range... " + str(np.min(ground_station_num_in_range)))
        print("  > Max. satellites in range... " + str(np.max(ground_station_num_in_range)))

    #################################

    #
    # Call the dynamic state algorithm which:
    #
    # (a) Output the gsl_if_bandwidth_<t>.txt files
    # (b) Output the fstate_<t>.txt files
    #
    if dynamic_state_algorithm == "algorithm_free_one_only_over_isls":

        return algorithm_free_one_only_over_isls(
            output_dynamic_state_dir,
            time_since_epoch_ns,
            satellites,
            ground_stations,
            sat_net_graph_only_satellites_with_isls,
            ground_station_satellites_in_range,
            num_isls_per_sat,
            sat_neighbor_to_if,
            list_gsl_interfaces_info,
            prev_output,
            enable_verbose_logs
        )

    elif dynamic_state_algorithm == "algorithm_free_gs_one_sat_many_only_over_isls":

        return algorithm_free_gs_one_sat_many_only_over_isls(
            output_dynamic_state_dir,
            time_since_epoch_ns,
            satellites,
            ground_stations,
            sat_net_graph_only_satellites_with_isls,
            ground_station_satellites_in_range,
            num_isls_per_sat,
            sat_neighbor_to_if,
            list_gsl_interfaces_info,
            prev_output,
            enable_verbose_logs
        )

    elif dynamic_state_algorithm == "algorithm_free_one_only_gs_relays":

        return algorithm_free_one_only_gs_relays(
            output_dynamic_state_dir,
            time_since_epoch_ns,
            satellites,
            ground_stations,
            sat_net_graph_all_with_only_gsls,
            num_isls_per_sat,
            list_gsl_interfaces_info,
            prev_output,
            enable_verbose_logs
        )

    elif dynamic_state_algorithm == "algorithm_paired_many_only_over_isls":

        return algorithm_paired_many_only_over_isls(
            output_dynamic_state_dir,
            time_since_epoch_ns,
            satellites,
            ground_stations,
            sat_net_graph_only_satellites_with_isls,
            ground_station_satellites_in_range,
            num_isls_per_sat,
            sat_neighbor_to_if,
            list_gsl_interfaces_info,
            prev_output,
            enable_verbose_logs
        )
    
    elif dynamic_state_algorithm == "algorithm_free_gs_one_sat_uplink_downlink_only_over_isls":

        return algorithm_free_gs_one_sat_uplink_downlink_only_over_isls(
            output_dynamic_state_dir,
            time_since_epoch_ns,
            satellites,
            ground_stations,
            sat_net_graph_only_satellites_with_isls,
            ground_station_satellites_in_range,
            num_isls_per_sat,
            sat_neighbor_to_if,
            list_gsl_interfaces_info,
            prev_output,
            enable_verbose_logs
        )
    
    elif dynamic_state_algorithm == "algorithm_free_gs_one_sat_uplink_downlink_only_over_isls_lasthop_splitting":

        return algorithm_free_gs_one_sat_uplink_downlink_only_over_isls_lasthop_splitting(
            output_dynamic_state_dir,
            time_since_epoch_ns,
            satellites,
            ground_stations,
            sat_net_graph_only_satellites_with_isls,
            ground_station_satellites_in_range,
            num_isls_per_sat,
            sat_neighbor_to_if,
            list_gsl_interfaces_info,
            prev_output,
            enable_verbose_logs
        )

    else:
        raise ValueError("Unknown dynamic state algorithm: " + str(dynamic_state_algorithm))

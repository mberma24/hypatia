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

from satgen.isls import *
from satgen.ground_stations import *
from satgen.tles import *
from satgen.interfaces import *
from .generate_dynamic_state import generate_dynamic_state
import os
import math
import multiprocessing


def worker(args):

    # Extract arguments
    (
        output_dynamic_state_dir,
        input_dir,
        simulation_end_time_ns,
        time_step_ns,
        offset_ns,
        max_gsl_length_m,
        max_isl_length_m,
        dynamic_state_algorithm,
        print_logs
     ) = args

    # Each worker reads its own input (ephem satellite objects cannot be shared between processes)
    ground_stations = read_ground_stations_extended(input_dir + "/ground_stations.txt")
    tles = read_tles(input_dir + "/tles.txt")
    satellites = tles["satellites"]
    list_isls = read_isls(input_dir + "/isls.txt", len(satellites))
    list_gsl_interfaces_info = read_gsl_interfaces_info(
        input_dir + "/gsl_interfaces_info.txt",
        len(satellites),
        len(ground_stations)
    )
    epoch = tles["epoch"]

    # Generate dynamic state
    generate_dynamic_state(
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
                                  # "algorithm_free_gs_one_sat_many_only_over_isls"
                                  # "algorithm_paired_many_only_over_isls"
        print_logs
    )


def help_dynamic_state(
        output_generated_data_dir, num_threads, name, time_step_ms, duration_s,
        max_gsl_length_m, max_isl_length_m, dynamic_state_algorithm, print_logs
):
    """
    Generate the dynamic state (forwarding state and GSL bandwidth files) for every time step.

    The time steps are split into num_threads contiguous intervals, each computed in its own
    process (so they really run in parallel, unlike threads under Python's GIL). The output
    does not depend on num_threads.
    """

    # Directory
    output_dynamic_state_dir = output_generated_data_dir + "/" + name + "/dynamic_state_" + str(time_step_ms) \
                               + "ms_for_" + str(duration_s) + "s"
    if not os.path.isdir(output_dynamic_state_dir):
        os.makedirs(output_dynamic_state_dir)
    input_dir = output_generated_data_dir + "/" + name

    # In nanoseconds
    simulation_end_time_ns = duration_s * 1000 * 1000 * 1000
    time_step_ns = time_step_ms * 1000 * 1000

    num_calculations = math.floor(simulation_end_time_ns / time_step_ns)
    num_threads = max(1, min(num_threads, num_calculations))
    calculations_per_thread = int(math.floor(float(num_calculations) / float(num_threads)))
    num_threads_with_one_more = num_calculations % num_threads

    # Prepare arguments
    current = 0
    list_args = []
    for i in range(num_threads):

        # How many time steps to calculate for
        num_time_steps = calculations_per_thread
        if i < num_threads_with_one_more:
            num_time_steps += 1

        # Print goal
        print("Process %d does interval [%.2f ms, %.2f ms]" % (
            i,
            (current * time_step_ns) / 1e6,
            ((current + num_time_steps) * time_step_ns) / 1e6
        ))

        list_args.append((
            output_dynamic_state_dir,
            input_dir,
            (current + num_time_steps) * time_step_ns,  # Intervals do not overlap (see seeding in generate_dynamic_state)
            time_step_ns,
            current * time_step_ns,
            max_gsl_length_m,
            max_isl_length_m,
            dynamic_state_algorithm,
            print_logs
        ))

        current += num_time_steps

    # Run in parallel
    if num_threads == 1:
        worker(list_args[0])
    else:
        with multiprocessing.Pool(num_threads) as pool:
            pool.map(worker, list_args)
